import asyncio
import io
import os
import wave
import httpx
import numpy as np
from dotenv import load_dotenv

load_dotenv()

DEFAULT_PHOWHISPER_MODEL = "mad1999/pho-whisper-tiny-ct2"
DEFAULT_STT_PROMPT = (
    "Datalogger Zephyr, BKIT, STM32F407, STM32, ESP32, RS485, Modbus, nhiệt độ, độ ẩm, "
    "âm lượng, độ sáng, tắt tiếng, chế độ ngủ, Wi-Fi, cảm biến, kiểm tra lỗi, khởi động lại."
)
_stt_http_client: httpx.AsyncClient | None = None


def _get_stt_http_client() -> httpx.AsyncClient:
    """Return a shared keep-alive AsyncClient for Groq Whisper STT requests."""
    global _stt_http_client
    if _stt_http_client is None or _stt_http_client.is_closed:
        _stt_http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5.0, read=20.0, write=10.0, pool=5.0)
        )
    return _stt_http_client


async def close_stt_http_client() -> None:
    """Close shared STT keep-alive AsyncClient during server shutdown."""
    global _stt_http_client
    if _stt_http_client is not None and not _stt_http_client.is_closed:
        await _stt_http_client.aclose()
    _stt_http_client = None

# Known Whisper silence/noise hallucination phrases from YouTube training data
HALLUCINATION_PHRASES = (
    "ghiền mì gõ",
    "hãy subscribe cho kênh",
    "để không bỏ lỡ những video hấp dẫn",
    "cảm ơn các bạn đã theo dõi",
    "hẹn gặp lại các bạn trong những video tiếp theo",
)

_pho_model = None


def _is_hallucination(text: str) -> bool:
    lowered = text.lower().strip()
    return any(phrase in lowered for phrase in HALLUCINATION_PHRASES)


def _get_phowhisper_model():
    """Lazy-load and cache the CTranslate2 PhoWhisper model on CPU (int8)."""
    global _pho_model
    if _pho_model is None:
        from faster_whisper import WhisperModel

        model_id = os.getenv("PHOWHISPER_MODEL", DEFAULT_PHOWHISPER_MODEL).strip()
        _pho_model = WhisperModel(model_id, device="cpu", compute_type="int8")
    return _pho_model


def pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 16000) -> bytes:
    """Wrap raw mono 16-bit PCM bytes into an in-memory WAV buffer."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def transcribe_with_phowhisper_sync(
    pcm_bytes: bytes,
    language: str = "vi",
) -> str:
    """Transcribe mono 16kHz 16-bit PCM bytes locally on CPU using PhoWhisper (faster-whisper)."""
    if not pcm_bytes:
        return ""
    model = _get_phowhisper_model()
    audio_f32 = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    segments, _ = model.transcribe(
        audio_f32,
        language=language,
        beam_size=1,
        vad_filter=True,
    )
    text = " ".join(seg.text.strip() for seg in segments if seg.no_speech_prob <= 0.6).strip()
    return "" if _is_hallucination(text) else text


async def _upload_wav_to_groq(
    filename: str,
    wav_bytes: bytes,
    api_key: str,
    model: str | None = None,
    language: str = "vi",
) -> str:
    model_name = model or os.getenv("GROQ_ASR_MODEL", "whisper-large-v3-turbo")
    headers = {"Authorization": f"Bearer {api_key}"}
    files = {"file": (filename, wav_bytes, "audio/wav")}
    prompt = os.getenv("STT_PROMPT", DEFAULT_STT_PROMPT).strip()
    data: dict[str, str] = {
        "model": model_name,
        "language": language,
        "response_format": "verbose_json",
    }
    if prompt:
        data["prompt"] = prompt

    client = _get_stt_http_client()
    resp: httpx.Response | None = None
    for attempt in range(2):
        try:
            resp = await client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers=headers,
                files=files,
                data=data,
            )
            if resp.is_error:
                raise RuntimeError(
                    f"Groq STT error {resp.status_code}: {resp.text[:300]}"
                )
            break
        except (httpx.TimeoutException, httpx.NetworkError):
            if attempt == 0:
                await asyncio.sleep(0.5)
                continue
            raise

    assert resp is not None
    payload = resp.json()
    segments = payload.get("segments", [])
    if segments and all(seg.get("no_speech_prob", 0.0) > 0.6 for seg in segments):
        return ""
    text = payload.get("text", "").strip()
    return "" if _is_hallucination(text) else text


def has_human_speech(pcm_bytes: bytes) -> bool:
    """Use Silero VAD (via faster-whisper) to check if PCM16 16kHz contains human speech."""
    if not pcm_bytes:
        return False
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    audio_f32 = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    segments = get_speech_timestamps(audio_f32, VadOptions(threshold=0.5))
    return len(segments) > 0


async def transcribe_pcm16(
    pcm_bytes: bytes,
    sample_rate: int = 16000,
    language: str = "vi",
) -> str:
    """Transcribe in-memory mono 16-bit PCM bytes using STT_PROVIDER (phowhisper or groq)."""
    if not pcm_bytes:
        return ""

    # Gate with local Silero VAD so non-speech noise never triggers Whisper hallucinations
    if not await asyncio.to_thread(has_human_speech, pcm_bytes):
        return ""

    provider = os.getenv("STT_PROVIDER", "phowhisper").strip().lower()
    if provider == "phowhisper":
        return await asyncio.to_thread(transcribe_with_phowhisper_sync, pcm_bytes, language)

    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if not groq_key:
        raise ValueError("Chưa cấu hình GROQ_API_KEY trong file .env")
    wav_bytes = pcm16_to_wav_bytes(pcm_bytes, sample_rate=sample_rate)
    return await _upload_wav_to_groq("stream.wav", wav_bytes, groq_key, language=language)
