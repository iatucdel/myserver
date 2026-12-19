import asyncio
import base64
import io
import logging
import os
from pathlib import Path
import re
import threading
import time
from typing import Any
import wave
import av
import edge_tts
import httpx
import numpy as np
from dotenv import load_dotenv

from app.opus_codec import encode_pcm16_to_opus_packets

load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_PIPER_MODEL_PATH = (
    Path(__file__).resolve().parents[1]
    / "models"
    / "piper"
    / "vi_VN-vais1000-medium.onnx"
)
DEFAULT_TTS_PROVIDER = "piper" if DEFAULT_PIPER_MODEL_PATH.exists() else "edge"
DEFAULT_EDGE_VOICE = "vi-VN-HoaiMyNeural"
DEFAULT_EDGE_RATE = "-10%"
DEFAULT_PIPER_LENGTH_SCALE = 1.1
DEFAULT_TTS_GAIN = 1.8
DEFAULT_TTS_MODEL = "gemini-2.5-flash-preview-tts"
DEFAULT_SAMPLE_RATE = 24000
DEFAULT_EDGE_TIMEOUT_S = 4.0
EDGE_COOLDOWN_S = 120.0
GOOGLE_TTS_MAX_CHARS = 180

_tts_http_client: httpx.AsyncClient | None = None
_edge_cooldown_until: float = 0.0
_piper_lock = threading.Lock()
_piper_voices: dict[str, object] = {}


def _get_tts_http_client() -> httpx.AsyncClient:
    """Return a shared keep-alive AsyncClient for HTTP TTS synthesis requests."""
    global _tts_http_client
    if _tts_http_client is None or _tts_http_client.is_closed:
        _tts_http_client = httpx.AsyncClient(timeout=15.0)
    return _tts_http_client


def _sanitize_tts_text(text: str) -> str:
    """Strip common Markdown formatting markers while keeping natural punctuation."""
    cleaned = re.sub(r"[*`#]+", "", text)
    return re.sub(r"\s+", " ", cleaned).strip()


_VN_TTS_LEXICON: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"°\s*C\b", re.IGNORECASE), " độ xê"),
    (re.compile(r"(?<=\d)\s*%"), " phần trăm"),
    (re.compile(r"(?<=\d)\.(?=\d)"), " phẩy "),
    (re.compile(r"\bESP32-S3\b", re.IGNORECASE), "e ét pê ba hai ét ba"),
    (re.compile(r"\bESP32\b", re.IGNORECASE), "e ét pê ba hai"),
    (re.compile(r"\bSTM32F407\b", re.IGNORECASE), "ét tê mờ ba hai ép bốn không bảy"),
    (re.compile(r"\bSTM32\b", re.IGNORECASE), "ét tê mờ ba hai"),
    (re.compile(r"\bRS-?485\b", re.IGNORECASE), "rờ ét bốn tám năm"),
    (re.compile(r"\bDatalogger\b", re.IGNORECASE), "bộ ghi dữ liệu"),
    (re.compile(r"\bModbus\b", re.IGNORECASE), "mốt bớt"),
    (re.compile(r"\bWi-?Fi\b", re.IGNORECASE), "oai phai"),
    (re.compile(r"\bUART\b", re.IGNORECASE), "u a rờ tê"),
    (re.compile(r"\bI2C\b", re.IGNORECASE), "i hai xê"),
    (re.compile(r"\bSPI\b", re.IGNORECASE), "ét pê i"),
    (re.compile(r"\bMCU\b", re.IGNORECASE), "vi điều khiển"),
    (re.compile(r"\bUSB\b", re.IGNORECASE), "u ét bê"),
    (re.compile(r"\bCOM\b"), "cổng com"),
    (re.compile(r"\bMCP\b"), "mờ xê pê"),
    (re.compile(r"\breset\b", re.IGNORECASE), "khởi động lại"),
    (re.compile(r"\btimeout\b", re.IGNORECASE), "quá thời gian chờ"),
    (re.compile(r"\bbaud\b", re.IGNORECASE), "tốc độ bao"),
    (re.compile(r"\bserver\b", re.IGNORECASE), "máy chủ"),
)


def _normalize_for_vietnamese_tts(text: str) -> str:
    """Convert English technical terms and units into Vietnamese phonetic equivalents for Piper."""
    out = _sanitize_tts_text(text)
    if not out:
        return ""
    for pattern, repl in _VN_TTS_LEXICON:
        out = pattern.sub(repl, out)
    return re.sub(r"\s+", " ", out).strip()


def split_sentences_for_tts(
    text: str,
    min_chars: int = 20,
    next_chunk_chars: int = 160,
) -> list[str]:
    """Keep sentence 1 short for low TTFA, then group remaining sentences into chunks."""
    raw_fragments: list[str] = []
    for raw_line in text.splitlines():
        line_no_bullet = re.sub(r"^\s*[-*+•]\s+", "", raw_line)
        cleaned_line = _sanitize_tts_text(line_no_bullet)
        if not cleaned_line:
            continue
        for frag in re.split(r"(?<=[.!?…])\s+", cleaned_line):
            frag = frag.strip()
            if frag:
                raw_fragments.append(frag)

    if not raw_fragments:
        return []

    merged: list[str] = []
    carry = ""
    for frag in raw_fragments:
        candidate = f"{carry} {frag}".strip() if carry else frag
        if re.match(r"^\d+[.)]$", candidate) or len(candidate) < min_chars:
            carry = candidate
        else:
            merged.append(candidate)
            carry = ""

    if carry:
        if merged:
            merged[-1] = f"{merged[-1]} {carry}".strip()
        else:
            merged.append(carry)

    if len(merged) <= 2 or next_chunk_chars <= 0:
        return merged

    grouped: list[str] = [merged[0]]
    buf = ""
    for sent in merged[1:]:
        candidate = f"{buf} {sent}".strip() if buf else sent
        if len(candidate) <= next_chunk_chars:
            buf = candidate
        else:
            if buf:
                grouped.append(buf)
            buf = sent
    if buf:
        grouped.append(buf)

    return grouped


def _extract_pcm16_from_inline_audio(raw_bytes: bytes, mime_type: str) -> tuple[bytes, int]:
    """Extract raw mono 16-bit PCM bytes and sample rate from Gemini inlineData."""
    if "wav" in mime_type.lower():
        with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
            return wf.readframes(wf.getnframes()), wf.getframerate()

    # Fallback for audio/L16;codec=pcm;rate=24000
    rate = DEFAULT_SAMPLE_RATE
    for part in mime_type.split(";"):
        if part.strip().startswith("rate="):
            rate = int(part.strip().split("=", 1)[1])
    return raw_bytes, rate


async def synthesize_with_gemini(
    text: str,
    api_key: str,
    model: str | None = None,
) -> tuple[bytes, int]:
    """Convert text to mono 16-bit PCM audio using Gemini TTS."""
    clean_text = _sanitize_tts_text(text)
    if not clean_text:
        return b"", DEFAULT_SAMPLE_RATE

    model_name = model or os.getenv("GEMINI_TTS_MODEL", DEFAULT_TTS_MODEL)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    payload = {
        "contents": [{"role": "user", "parts": [{"text": clean_text}]}],
        "generationConfig": {"responseModalities": ["AUDIO"]},
    }

    client = _get_tts_http_client()
    max_attempts = 4
    resp: httpx.Response | None = None
    for attempt in range(max_attempts):
        resp = await client.post(
            url,
            headers={"x-goog-api-key": api_key},
            json=payload,
            timeout=45.0,
        )
        if resp.status_code in (429, 503) and attempt < max_attempts - 1:
            retry_after = resp.headers.get("retry-after", "")
            try:
                delay_s = float(retry_after) if retry_after else 2.0 * (2 ** attempt)
            except ValueError:
                delay_s = 2.0 * (2 ** attempt)
            delay_s = min(max(delay_s, 0.5), 15.0)
            logger.warning(
                "Gemini TTS API returned %d; retrying in %.1fs (%d/%d)",
                resp.status_code,
                delay_s,
                attempt + 1,
                max_attempts,
            )
            await asyncio.sleep(delay_s)
            continue
        if resp.is_error:
            raise RuntimeError(
                f"Gemini TTS API error ({resp.status_code}): {resp.text[:300]}"
            )
        break

    assert resp is not None
    parts = resp.json()["candidates"][0]["content"]["parts"]
    inline = next((p["inlineData"] for p in parts if "inlineData" in p), None)
    if not inline or "data" not in inline:
        raise ValueError("Gemini TTS response missing inlineData audio payload")
    raw_bytes = base64.b64decode(inline["data"])
    return _extract_pcm16_from_inline_audio(raw_bytes, inline.get("mimeType", "audio/wav"))


def _decode_mp3_to_pcm16(
    mp3_bytes: bytes,
    target_sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> tuple[bytes, int]:
    """Decode EdgeTTS MP3 bytes into mono PCM16 at target_sample_rate via PyAV."""
    if not mp3_bytes:
        return b"", target_sample_rate

    with av.open(io.BytesIO(mp3_bytes)) as container:
        resampler = av.AudioResampler(
            format="s16",
            layout="mono",
            rate=target_sample_rate,
        )
        chunks: list[bytes] = []
        for frame in container.decode(audio=0):
            for out_frame in resampler.resample(frame):
                chunks.append(out_frame.to_ndarray().tobytes())
        for out_frame in resampler.resample(None):
            chunks.append(out_frame.to_ndarray().tobytes())
    return b"".join(chunks), target_sample_rate


def _split_for_google_tts(text: str, max_chars: int = GOOGLE_TTS_MAX_CHARS) -> list[str]:
    """Split sanitized text into chunks <= max_chars at punctuation or word boundaries."""
    chunks: list[str] = []
    remaining = text.strip()
    while remaining:
        if len(remaining) <= max_chars:
            chunks.append(remaining)
            break
        window = remaining[:max_chars]
        split_at = -1
        for sep in (". ", "! ", "? ", "; ", ", ", ": ", " "):
            idx = window.rfind(sep)
            if idx > max_chars // 3:
                split_at = idx + len(sep)
                break
        if split_at <= 0:
            split_at = max_chars
        part = remaining[:split_at].strip()
        if part:
            chunks.append(part)
        remaining = remaining[split_at:].strip()
    return chunks


async def synthesize_with_google_tts(
    text: str,
    lang: str = "vi",
    target_sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> tuple[bytes, int]:
    """Convert text to mono 16-bit PCM audio using Google Translate TTS endpoint."""
    clean_text = _sanitize_tts_text(text)
    if not clean_text:
        return b"", target_sample_rate

    url = "https://translate.google.com/translate_tts"
    headers = {"User-Agent": "Mozilla/5.0"}
    client = _get_tts_http_client()
    pcm_parts: list[bytes] = []

    for segment in _split_for_google_tts(clean_text):
        resp = await client.get(
            url,
            params={"ie": "UTF-8", "client": "tw-ob", "tl": lang, "q": segment},
            headers=headers,
            timeout=10.0,
        )
        if resp.is_error:
            raise RuntimeError(
                f"Google TTS HTTP {resp.status_code}: {resp.text[:200]}"
            )
        pcm_seg, _ = await asyncio.to_thread(
            _decode_mp3_to_pcm16,
            resp.content,
            target_sample_rate,
        )
        if pcm_seg:
            pcm_parts.append(pcm_seg)

    return b"".join(pcm_parts), target_sample_rate


async def synthesize_with_edge_tts(
    text: str,
    voice: str | None = None,
    rate: str | None = None,
    target_sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> tuple[bytes, int]:
    """Convert text to mono 16-bit PCM audio using Microsoft Edge TTS."""
    clean_text = _sanitize_tts_text(text)
    if not clean_text:
        return b"", target_sample_rate

    voice_name = voice or os.getenv("EDGE_TTS_VOICE", DEFAULT_EDGE_VOICE)
    rate_str = rate or os.getenv("EDGE_TTS_RATE", DEFAULT_EDGE_RATE)
    try:
        timeout_s = float(os.getenv("EDGE_TTS_TIMEOUT_S", str(DEFAULT_EDGE_TIMEOUT_S)))
    except ValueError:
        timeout_s = DEFAULT_EDGE_TIMEOUT_S

    async def _collect_mp3() -> bytes:
        comm = edge_tts.Communicate(clean_text, voice=voice_name, rate=rate_str)
        mp3_buf = bytearray()
        async for chunk in comm.stream():
            if chunk.get("type") == "audio":
                mp3_buf.extend(chunk["data"])
        return bytes(mp3_buf)

    mp3_bytes = await asyncio.wait_for(_collect_mp3(), timeout=timeout_s)
    if not mp3_bytes:
        raise RuntimeError("EdgeTTS returned empty audio")
    return await asyncio.to_thread(
        _decode_mp3_to_pcm16,
        mp3_bytes,
        target_sample_rate,
    )


def _resample_pcm16_mono(pcm_bytes: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Resample mono int16 PCM bytes from src_rate to dst_rate via PyAV."""
    if not pcm_bytes or src_rate == dst_rate:
        return pcm_bytes

    arr = np.frombuffer(pcm_bytes, dtype=np.int16).reshape(1, -1)
    frame = av.AudioFrame.from_ndarray(arr, format="s16", layout="mono")
    frame.sample_rate = src_rate

    resampler = av.AudioResampler(format="s16", layout="mono", rate=dst_rate)
    out_chunks: list[bytes] = []
    for out_frame in resampler.resample(frame):
        out_chunks.append(out_frame.to_ndarray().tobytes())
    for out_frame in resampler.resample(None):
        out_chunks.append(out_frame.to_ndarray().tobytes())
    return b"".join(out_chunks)


def _piper_model_path(model_path: str | Path | None = None) -> Path:
    path = Path(model_path or os.getenv("PIPER_MODEL_PATH", "").strip() or DEFAULT_PIPER_MODEL_PATH)
    if not path.is_file():
        raise FileNotFoundError(f"Piper voice model not found: {path}")
    return path


async def preload_piper() -> None:
    """Prime the same voice cache used by synthesis before accepting requests."""
    if os.getenv("TTS_PROVIDER", DEFAULT_TTS_PROVIDER).strip().lower() != "piper":
        return
    if os.getenv("PIPER_PRELOAD", "true").strip().lower() in {"0", "false", "off", "no"}:
        return
    start = time.perf_counter()
    try:
        path = _piper_model_path()
        await asyncio.to_thread(_get_piper_voice, path)
    except Exception as exc:
        logger.warning("Piper preload failed (%s). Will retry on the first speech request.", exc)
        return
    logger.info("Piper voice %s ready in %.3f s", path.name, time.perf_counter() - start)


def _get_piper_voice(model_path: Path):
    """Lazily load and cache a PiperVoice ONNX model in memory."""
    key = str(model_path.resolve())
    with _piper_lock:
        cached = _piper_voices.get(key)
        if cached is not None:
            return cached
        try:
            from piper_tts.voice import PiperVoice
        except ImportError:
            from piper.voice import PiperVoice
        voice = PiperVoice.load(key)
        _piper_voices[key] = voice
        return voice


def _get_piper_length_scale(length_scale: float | None = None) -> float:
    """Resolve Piper length_scale (<1.0 faster, >1.0 slower) from arg or PIPER_LENGTH_SCALE."""
    if length_scale is not None:
        return max(0.5, min(2.0, float(length_scale)))
    raw = os.getenv("PIPER_LENGTH_SCALE", str(DEFAULT_PIPER_LENGTH_SCALE)).strip()
    try:
        return max(0.5, min(2.0, float(raw)))
    except ValueError:
        return DEFAULT_PIPER_LENGTH_SCALE


def _synthesize_piper_sync(
    clean_text: str,
    model_path: Path,
    target_sample_rate: int,
    length_scale: float,
) -> tuple[bytes, int]:
    voice = _get_piper_voice(model_path)
    try:
        from piper_tts.config import SynthesisConfig
    except ImportError:
        from piper.config import SynthesisConfig

    syn_cfg = SynthesisConfig(length_scale=length_scale)
    pcm_chunks: list[bytes] = []
    src_rate = target_sample_rate
    for chunk in voice.synthesize(clean_text, syn_config=syn_cfg):
        src_rate = int(getattr(chunk, "sample_rate", src_rate))
        raw = getattr(chunk, "audio_int16_bytes", b"")
        if raw:
            pcm_chunks.append(raw)
    pcm_bytes = b"".join(pcm_chunks)
    if not pcm_bytes:
        return b"", target_sample_rate
    resampled = _resample_pcm16_mono(pcm_bytes, src_rate, target_sample_rate)
    return resampled, target_sample_rate


async def synthesize_with_piper(
    text: str,
    model_path: str | Path | None = None,
    target_sample_rate: int = DEFAULT_SAMPLE_RATE,
    length_scale: float | None = None,
) -> tuple[bytes, int]:
    """Convert text to mono 16-bit PCM audio offline using Piper ONNX TTS."""
    spoken_text = _normalize_for_vietnamese_tts(text)
    if not spoken_text:
        return b"", target_sample_rate

    resolved_path = _piper_model_path(model_path)

    resolved_scale = _get_piper_length_scale(length_scale)
    return await asyncio.to_thread(
        _synthesize_piper_sync,
        spoken_text,
        resolved_path,
        target_sample_rate,
        resolved_scale,
    )


def _get_tts_gain(gain: float | None = None) -> float:
    """Resolve output loudness multiplier (1.0 = original, >1.0 louder) from arg or TTS_GAIN."""
    if gain is not None:
        return max(0.1, min(4.0, float(gain)))
    raw = os.getenv("TTS_GAIN", str(DEFAULT_TTS_GAIN)).strip()
    try:
        return max(0.1, min(4.0, float(raw)))
    except ValueError:
        return DEFAULT_TTS_GAIN


def _apply_pcm16_gain(pcm_bytes: bytes, gain: float) -> bytes:
    """Boost or attenuate PCM16 mono audio using tanh soft-limiting above 1.0 to avoid harsh clipping."""
    if not pcm_bytes or abs(gain - 1.0) < 1e-3:
        return pcm_bytes

    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    if gain < 1.0:
        processed = np.clip(samples * gain, -1.0, 1.0)
    else:
        # Scale by 1 / tanh(gain) would normalize peaks down; raw tanh(x * gain) boosts RMS cleanly
        processed = np.tanh(samples * gain)
    return np.round(processed * 32767.0).astype(np.int16).tobytes()


async def _synthesize_pcm16_raw(text: str) -> tuple[bytes, int]:
    """Dispatch text to the configured TTS provider without post-processing gain."""
    provider = os.getenv("TTS_PROVIDER", DEFAULT_TTS_PROVIDER).strip().lower()
    if provider == "piper":
        try:
            pcm_bytes, sample_rate = await synthesize_with_piper(text)
            if pcm_bytes:
                return pcm_bytes, sample_rate
            raise RuntimeError("Piper TTS returned 0 bytes of PCM")
        except Exception as exc:
            logger.warning("Piper TTS failed (%s); falling back to Google TTS", exc)
            return await synthesize_with_google_tts(text)
    if provider == "google":
        return await synthesize_with_google_tts(text)
    if provider == "gemini":
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise ValueError("Chưa cấu hình GEMINI_API_KEY trong file .env")
        return await synthesize_with_gemini(text, api_key)

    global _edge_cooldown_until
    if time.monotonic() < _edge_cooldown_until:
        return await synthesize_with_google_tts(text)

    try:
        pcm_bytes, sample_rate = await synthesize_with_edge_tts(text)
        if pcm_bytes:
            return pcm_bytes, sample_rate
        raise RuntimeError("EdgeTTS returned 0 bytes of PCM")
    except Exception as exc:
        _edge_cooldown_until = time.monotonic() + EDGE_COOLDOWN_S
        logger.warning(
            "EdgeTTS failed (%s); switching to Google TTS fallback for %.0fs",
            exc,
            EDGE_COOLDOWN_S,
        )
        return await synthesize_with_google_tts(text)


async def text_to_pcm16(text: str) -> tuple[bytes, int]:
    """Synthesize Vietnamese speech into (pcm16_bytes, sample_rate) with configured gain."""
    if not text.strip():
        return b"", DEFAULT_SAMPLE_RATE
    pcm_bytes, sample_rate = await _synthesize_pcm16_raw(text)
    gain = _get_tts_gain()
    if pcm_bytes and abs(gain - 1.0) >= 1e-3:
        pcm_bytes = await asyncio.to_thread(_apply_pcm16_gain, pcm_bytes, gain)
    return pcm_bytes, sample_rate


async def text_to_opus_packets(
    text: str,
    target_sample_rate: int = DEFAULT_SAMPLE_RATE,
    frame_duration_ms: int = 60,
) -> list[bytes]:
    """Synthesize speech and encode into 60ms mono Opus packets ready for WebSocket streaming."""
    pcm_bytes, src_rate = await text_to_pcm16(text)
    if not pcm_bytes:
        return []
    return await asyncio.to_thread(
        encode_pcm16_to_opus_packets,
        pcm_bytes,
        src_sample_rate=src_rate,
        target_sample_rate=target_sample_rate,
        frame_duration_ms=frame_duration_ms,
    )


def get_tts_runtime_status() -> dict[str, Any]:
    """Return active TTS provider, gain, speed, and fallback state."""
    now = time.monotonic()
    cooldown_rem = max(0, int(_edge_cooldown_until - now))
    return {
        "provider": os.getenv("TTS_PROVIDER", DEFAULT_TTS_PROVIDER).strip().lower(),
        "gain": _get_tts_gain(),
        "piper_length_scale": _get_piper_length_scale(),
        "piper_available": DEFAULT_PIPER_MODEL_PATH.exists(),
        "edge_rate": os.getenv("EDGE_TTS_RATE", DEFAULT_EDGE_RATE),
        "edge_cooldown_remaining_s": cooldown_rem,
    }


def set_runtime_tts_config(
    provider: str | None = None,
    gain: float | None = None,
    piper_length_scale: float | None = None,
) -> dict[str, Any]:
    """Update runtime TTS provider, loudness gain, and Piper reading speed."""
    if provider is not None:
        cleaned = provider.strip().lower()
        if cleaned not in ("piper", "google", "edge", "gemini"):
            raise ValueError(f"TTS provider không hợp lệ: {provider}")
        os.environ["TTS_PROVIDER"] = cleaned
    if gain is not None:
        clamped_gain = _get_tts_gain(gain)
        os.environ["TTS_GAIN"] = f"{clamped_gain:.2f}"
    if piper_length_scale is not None:
        clamped_scale = _get_piper_length_scale(piper_length_scale)
        os.environ["PIPER_LENGTH_SCALE"] = f"{clamped_scale:.2f}"
    return get_tts_runtime_status()


async def close_tts_http_client() -> None:
    """Close shared TTS keep-alive AsyncClient during server shutdown."""
    global _tts_http_client
    if _tts_http_client is not None and not _tts_http_client.is_closed:
        await _tts_http_client.aclose()
    _tts_http_client = None
