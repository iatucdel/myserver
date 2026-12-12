from collections import deque
from typing import Callable
import numpy as np

SAMPLE_RATE = 16000
FRAME_MS = 60
SAMPLES_PER_FRAME = SAMPLE_RATE * FRAME_MS // 1000  # 960 samples = 1920 bytes
BYTES_PER_FRAME = SAMPLES_PER_FRAME * 2

# Datalogger Host SileroVAD parameters
VAD_CHUNK_SAMPLES = 512                              # 32 ms @ 16 kHz
VAD_CHUNK_BYTES = VAD_CHUNK_SAMPLES * 2              # 1024 bytes
VAD_CHUNK_MS = VAD_CHUNK_SAMPLES * 1000 // SAMPLE_RATE  # 32 ms
VAD_CONTEXT_SAMPLES = 64

THRESHOLD_HIGH = 0.5
THRESHOLD_LOW = 0.2
WINDOW_SIZE = 5
FRAME_WINDOW_THRESHOLD = 3
SILENCE_TIMEOUT_MS = 1000
PRE_ROLL_FRAMES = 10                                 # 10 * 60 ms = 600 ms
MIN_UTTERANCE_BYTES = BYTES_PER_FRAME * 15           # > 0.9 s (28,800 bytes)


class SileroChunkDetector:
    """Stateful Silero VAD runner processing 512-sample (32ms) chunks sequentially."""

    def __init__(self) -> None:
        from faster_whisper.vad import get_vad_model

        self._session = get_vad_model().session
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, VAD_CONTEXT_SAMPLES), dtype=np.float32)

    def __call__(self, chunk_pcm16: bytes) -> float:
        audio_f32 = np.frombuffer(chunk_pcm16, dtype=np.int16).astype(np.float32) / 32768.0
        audio_input = np.concatenate([self._context, audio_f32.reshape(1, -1)], axis=1)
        out, self._h, self._c = self._session.run(
            None,
            {"input": audio_input, "h": self._h, "c": self._c},
        )
        self._context = audio_input[:, -VAD_CONTEXT_SAMPLES:]
        return float(out.item())


class DataloggerHostVADSegmenter:
    """Dual-probability Silero VAD segmenter for Datalogger Host server streaming."""

    def __init__(
        self,
        chunk_prob_fn: Callable[[bytes], float] | None = None,
        threshold_high: float = THRESHOLD_HIGH,
        threshold_low: float = THRESHOLD_LOW,
        frame_window_threshold: int = FRAME_WINDOW_THRESHOLD,
        silence_timeout_ms: int = SILENCE_TIMEOUT_MS,
        pre_roll_frames: int = PRE_ROLL_FRAMES,
        min_utterance_bytes: int = MIN_UTTERANCE_BYTES,
    ) -> None:
        self._prob_fn = chunk_prob_fn if chunk_prob_fn is not None else SileroChunkDetector()
        self.threshold_high = threshold_high
        self.threshold_low = threshold_low
        self.frame_window_threshold = frame_window_threshold
        self.silence_timeout_ms = silence_timeout_ms
        self.pre_roll_frames = pre_roll_frames
        self.min_utterance_bytes = min_utterance_bytes

        self._pcm_buf = bytearray()
        self._asr_audio: list[bytes] = []
        self._voice_window: deque[bool] = deque(maxlen=WINDOW_SIZE)
        self._last_is_voice = False
        self._client_have_voice = False
        self._silence_ms = 0

    @property
    def is_active(self) -> bool:
        """True while user is speaking or inside an active utterance."""
        return self._client_have_voice or self._voice_window.count(True) > 0

    def reset_audio_states(self) -> None:
        """Reset utterance and VAD tracking buffers (keeps ONNX hidden state smooth or resets it)."""
        self._pcm_buf.clear()
        self._asr_audio.clear()
        self._voice_window.clear()
        self._last_is_voice = False
        self._client_have_voice = False
        self._silence_ms = 0
        if hasattr(self._prob_fn, "reset"):
            self._prob_fn.reset()

    def process_frame(self, frame_pcm: bytes) -> bytes | None:
        """Feed one 60ms PCM16 frame. Returns complete utterance PCM when speech stops."""
        self._pcm_buf.extend(frame_pcm)
        self._asr_audio.append(frame_pcm)

        have_voice = False
        voice_stop = False

        while len(self._pcm_buf) >= VAD_CHUNK_BYTES:
            chunk = bytes(self._pcm_buf[:VAD_CHUNK_BYTES])
            del self._pcm_buf[:VAD_CHUNK_BYTES]

            speech_prob = self._prob_fn(chunk)
            if speech_prob >= self.threshold_high:
                is_voice = True
            elif speech_prob <= self.threshold_low:
                is_voice = False
            else:
                is_voice = self._last_is_voice

            self._last_is_voice = is_voice
            self._voice_window.append(is_voice)
            have_voice = self._voice_window.count(True) >= self.frame_window_threshold

            if self._client_have_voice and not have_voice:
                self._silence_ms += VAD_CHUNK_MS
                if self._silence_ms >= self.silence_timeout_ms:
                    voice_stop = True
            if have_voice:
                self._client_have_voice = True
                self._silence_ms = 0
                voice_stop = False

        if not have_voice and not self._client_have_voice:
            self._asr_audio = self._asr_audio[-self.pre_roll_frames :]
            return None

        if voice_stop:
            pcm_bytes = b"".join(self._asr_audio)
            self.reset_audio_states()
            if len(pcm_bytes) > self.min_utterance_bytes:
                return pcm_bytes
        return None
