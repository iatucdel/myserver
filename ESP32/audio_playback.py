import asyncio
import threading
import numpy as np
import sounddevice as sd

DEFAULT_PLAYBACK_RATE = 24000


class SpeakerAudioPlayback:
    """Hardware abstraction for ESP32 I2S speaker simulated via PC audio output."""

    def __init__(self, sample_rate: int = DEFAULT_PLAYBACK_RATE) -> None:
        self.sample_rate = sample_rate
        self._buffer = bytearray()
        self._lock = threading.Lock()
        self._stream: sd.OutputStream | None = None
        self._active = False

    def start(self) -> None:
        """Open speaker output stream for streaming PCM16 audio."""
        if self._stream is not None:
            self._active = True
            return

        with self._lock:
            self._buffer.clear()

        def _callback(outdata: np.ndarray, frames: int, time_info, status) -> None:
            needed = frames * 2
            with self._lock:
                avail = min(len(self._buffer), needed)
                chunk = bytes(self._buffer[:avail]) if avail else b""
                if avail:
                    del self._buffer[:avail]

            sample_count = avail // 2
            if sample_count > 0:
                outdata[:sample_count, 0] = np.frombuffer(
                    chunk[: sample_count * 2], dtype=np.int16
                )
            if sample_count < frames:
                outdata[sample_count:, 0] = 0

        self._active = True
        self._stream = sd.OutputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="int16",
            callback=_callback,
        )
        self._stream.start()

    def write_pcm(self, pcm_bytes: bytes) -> None:
        """Queue decoded mono PCM16 audio bytes into playback FIFO."""
        if not pcm_bytes or not self._active:
            return
        with self._lock:
            self._buffer.extend(pcm_bytes)

    async def drain(self, tail_delay_s: float = 0.12) -> None:
        """Wait until queued PCM bytes finish draining to the output device."""
        while self._active:
            with self._lock:
                remaining = len(self._buffer)
            if remaining == 0:
                await asyncio.sleep(tail_delay_s)
                return
            await asyncio.sleep(0.02)

    def stop(self) -> None:
        """Stop playback immediately and discard any buffered audio."""
        self._active = False
        with self._lock:
            self._buffer.clear()
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
