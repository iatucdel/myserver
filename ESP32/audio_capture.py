import asyncio
import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000
FRAME_DURATION_MS = 60
SAMPLES_PER_FRAME = SAMPLE_RATE * FRAME_DURATION_MS // 1000  # 960 samples = 60ms


class MicAudioCapture:
    """Hardware abstraction for ESP32 I2S microphone simulated via PC microphone."""

    def __init__(
        self,
        sample_rate: int = SAMPLE_RATE,
        frame_duration_ms: int = FRAME_DURATION_MS,
    ) -> None:
        self.sample_rate = sample_rate
        self.frame_duration_ms = frame_duration_ms
        self.samples_per_frame = sample_rate * frame_duration_ms // 1000
        self._queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._stream: sd.InputStream | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        """Open microphone input stream and push 60ms PCM16 frames into the queue."""
        if self._stream is not None:
            return
        self._loop = loop
        while not self._queue.empty():
            self._queue.get_nowait()

        def _callback(indata: np.ndarray, frames: int, time_info, status) -> None:
            loop.call_soon_threadsafe(self._queue.put_nowait, indata.copy().tobytes())

        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="int16",
            blocksize=self.samples_per_frame,
            callback=_callback,
        )
        self._stream.start()

    def stop(self) -> None:
        """Close the microphone input stream and wake any pending reader."""
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._queue.put_nowait, None)

    async def read_frame(self) -> bytes | None:
        """Wait for and return the next 60ms PCM16 frame, or None when stopped."""
        return await self._queue.get()
