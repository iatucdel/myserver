import inspect
import json
from typing import Any, Callable
import websockets

from app.opus_codec import OpusDecoder, OpusEncoder


class ESP32WSClient:
    """Explicit WebSocket communication layer between ESP32 and myserver."""

    def __init__(
        self,
        ws_url: str = "ws://127.0.0.1:8000/datalogger-host/v1/",
        device_id: str = "AA:BB:CC:DD:EE:FF",
        sample_rate: int = 16000,
        frame_duration_ms: int = 60,
        enable_mcp: bool = True,
    ) -> None:
        self.ws_url = ws_url
        self.device_id = device_id
        self.sample_rate = sample_rate
        self.frame_duration_ms = frame_duration_ms
        self.enable_mcp = enable_mcp
        self.server_sample_rate = 24000
        self.session_id: str | None = None
        self._ws = None
        self._encoder = OpusEncoder(sample_rate=sample_rate, frame_duration_ms=frame_duration_ms)
        self._decoder = OpusDecoder(sample_rate=self.server_sample_rate)

    def reset_decoder(self) -> None:
        """Reset Opus decoder state before starting a new TTS audio response."""
        self._decoder = OpusDecoder(sample_rate=self.server_sample_rate)

    async def connect(self) -> dict:
        """Connect to server WebSocket and perform Datalogger Host `hello` handshake."""
        self._ws = await websockets.connect(
            self.ws_url,
            additional_headers={"Device-Id": self.device_id},
        )
        hello_msg = {
            "type": "hello",
            "version": 3,
            "audio_params": {
                "format": "opus",
                "sample_rate": self.sample_rate,
                "channels": 1,
                "frame_duration": self.frame_duration_ms,
            },
            "features": {"mcp": self.enable_mcp, "aec": False},
        }
        await self._ws.send(json.dumps(hello_msg))
        ack = json.loads(await self._ws.recv())
        self.session_id = ack["session_id"]
        self.server_sample_rate = int(ack.get("audio_params", {}).get("sample_rate", 24000))
        self.reset_decoder()
        return ack

    async def start_listening(self, mode: str = "auto") -> None:
        """Notify server that ESP32 is starting to stream microphone audio."""
        await self._ws.send(
            json.dumps(
                {
                    "session_id": self.session_id,
                    "type": "listen",
                    "state": "start",
                    "mode": mode,
                }
            )
        )

    async def stop_listening(self) -> None:
        """Notify server that ESP32 stopped streaming microphone audio."""
        await self._ws.send(
            json.dumps(
                {
                    "session_id": self.session_id,
                    "type": "listen",
                    "state": "stop",
                }
            )
        )

    async def send_pcm_frame(self, pcm_frame: bytes) -> None:
        """Encode a 60ms PCM16 frame to Opus and send as binary WebSocket frame."""
        for opus_pkt in self._encoder.encode_frame(pcm_frame):
            await self._ws.send(opus_pkt)

    async def send_mcp_payload(self, payload: dict[str, Any]) -> None:
        """Send an MCP JSON-RPC 2.0 response or notification envelope to the server."""
        if self._ws is None:
            return
        await self._ws.send(
            json.dumps(
                {
                    "session_id": self.session_id,
                    "type": "mcp",
                    "payload": payload,
                }
            )
        )

    async def receive_loop(
        self,
        on_message: Callable[[dict], Any],
        on_audio: Callable[[bytes], None] | None = None,
    ) -> None:
        """Listen for JSON control messages and binary Opus TTS frames from the server."""
        async for raw in self._ws:
            if isinstance(raw, str):
                msg = json.loads(raw)
                if msg.get("type") == "tts" and msg.get("state") == "start":
                    self.reset_decoder()
                maybe_awaitable = on_message(msg)
                if inspect.isawaitable(maybe_awaitable):
                    await maybe_awaitable
            elif isinstance(raw, (bytes, bytearray)) and on_audio is not None:
                pcm_bytes = self._decoder.decode_packet(bytes(raw))
                if pcm_bytes:
                    on_audio(pcm_bytes)

    async def close(self) -> None:
        """Close WebSocket connection cleanly."""
        if self._ws is not None:
            await self._ws.close()
            self._ws = None
