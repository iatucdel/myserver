import av
import numpy as np


class OpusEncoder:
    """Encode mono 16-bit PCM frames into raw Opus packets (default 60ms @ 16kHz)."""

    def __init__(self, sample_rate: int = 16000, frame_duration_ms: int = 60) -> None:
        self.sample_rate = sample_rate
        self.frame_duration_ms = frame_duration_ms
        self.samples_per_frame = sample_rate * frame_duration_ms // 1000
        self.bytes_per_frame = self.samples_per_frame * 2

        self._codec = av.CodecContext.create("libopus", "w")
        self._codec.sample_rate = sample_rate
        self._codec.layout = "mono"
        self._codec.format = "s16"
        self._codec.bit_rate = 24000
        self._codec.options = {"frame_duration": str(frame_duration_ms)}
        self._codec.open()
        self._pts = 0

    def encode_frame(self, pcm_frame: bytes) -> list[bytes]:
        """Encode one PCM16 frame (zero-padding tail if short) into raw Opus packet bytes."""
        if not pcm_frame:
            return []

        if len(pcm_frame) < self.bytes_per_frame:
            pcm_frame = pcm_frame + b"\x00" * (self.bytes_per_frame - len(pcm_frame))

        samples = np.frombuffer(pcm_frame[: self.bytes_per_frame], dtype=np.int16).reshape(1, -1)
        frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
        frame.sample_rate = self.sample_rate
        frame.pts = self._pts
        self._pts += self.samples_per_frame

        return [bytes(pkt) for pkt in self._codec.encode(frame)]


class OpusDecoder:
    """Decode raw Opus packets into mono 16-bit PCM bytes."""

    def __init__(self, sample_rate: int = 16000) -> None:
        self.sample_rate = sample_rate
        self._codec = av.CodecContext.create("libopus", "r")
        self._codec.sample_rate = sample_rate
        self._codec.layout = "mono"
        self._codec.open()
        self._resampler = av.AudioResampler(format="s16", layout="mono", rate=sample_rate)

    def decode_packet(self, opus_bytes: bytes) -> bytes:
        """Decode one raw Opus packet into PCM16 bytes."""
        if not opus_bytes:
            return b""

        pkt = av.Packet(opus_bytes)
        pcm_chunks: list[bytes] = []
        for frame in self._codec.decode(pkt):
            for resampled in self._resampler.resample(frame):
                pcm_chunks.append(resampled.to_ndarray().tobytes())
        return b"".join(pcm_chunks)


def resample_pcm16(pcm_bytes: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Resample mono PCM16 bytes from src_rate to dst_rate via PyAV."""
    if not pcm_bytes or src_rate == dst_rate:
        return pcm_bytes

    samples = np.frombuffer(pcm_bytes, dtype=np.int16).reshape(1, -1)
    frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
    frame.sample_rate = src_rate

    resampler = av.AudioResampler(format="s16", layout="mono", rate=dst_rate)
    chunks: list[bytes] = []
    for out_frame in resampler.resample(frame):
        chunks.append(out_frame.to_ndarray().tobytes())
    for out_frame in resampler.resample(None):
        chunks.append(out_frame.to_ndarray().tobytes())
    return b"".join(chunks)


def encode_pcm16_to_opus_packets(
    pcm_bytes: bytes,
    src_sample_rate: int = 24000,
    target_sample_rate: int = 24000,
    frame_duration_ms: int = 60,
) -> list[bytes]:
    """Resample PCM16 audio to target_sample_rate and split into 60ms Opus packets."""
    if not pcm_bytes:
        return []

    pcm_target = resample_pcm16(pcm_bytes, src_sample_rate, target_sample_rate)
    encoder = OpusEncoder(sample_rate=target_sample_rate, frame_duration_ms=frame_duration_ms)
    step = encoder.bytes_per_frame
    packets: list[bytes] = []
    for offset in range(0, len(pcm_target), step):
        packets.extend(encoder.encode_frame(pcm_target[offset : offset + step]))
    return packets
