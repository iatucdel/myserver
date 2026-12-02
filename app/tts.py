import asyncio
import base64
import io
import logging
import os
import re
import wave
import av
import edge_tts
import httpx
from dotenv import load_dotenv

from app.opus_codec import encode_pcm16_to_opus_packets

load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_TTS_PROVIDER = "edge"
DEFAULT_EDGE_VOICE = "vi-VN-HoaiMyNeural"
DEFAULT_EDGE_RATE = "+0%"
DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"
DEFAULT_SAMPLE_RATE = 24000


def _sanitize_tts_text(text: str) -> str:
    """Strip common Markdown formatting markers while keeping natural punctuation."""
    cleaned = re.sub(r"[*`#]+", "", text)
    return re.sub(r"\s+", " ", cleaned).strip()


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

    async with httpx.AsyncClient(timeout=45.0) as client:
        max_attempts = 4
        resp: httpx.Response | None = None
        for attempt in range(max_attempts):
            resp = await client.post(url, params={"key": api_key}, json=payload)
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

    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            comm = edge_tts.Communicate(clean_text, voice=voice_name, rate=rate_str)
            mp3_buf = bytearray()
            async for chunk in comm.stream():
                if chunk.get("type") == "audio":
                    mp3_buf.extend(chunk["data"])
            return await asyncio.to_thread(
                _decode_mp3_to_pcm16,
                bytes(mp3_buf),
                target_sample_rate,
            )
        except Exception as exc:
            last_exc = exc
            if attempt == 0:
                logger.warning("EdgeTTS transient error (%s); retrying in 1.0s", exc)
                await asyncio.sleep(1.0)
    assert last_exc is not None
    raise last_exc


async def text_to_pcm16(text: str) -> tuple[bytes, int]:
    """Synthesize Vietnamese speech into (pcm16_bytes, sample_rate)."""
    if not text.strip():
        return b"", DEFAULT_SAMPLE_RATE
    provider = os.getenv("TTS_PROVIDER", DEFAULT_TTS_PROVIDER).strip().lower()
    if provider == "gemini":
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise ValueError("Chưa cấu hình GEMINI_API_KEY trong file .env")
        return await synthesize_with_gemini(text, api_key)
    return await synthesize_with_edge_tts(text)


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
