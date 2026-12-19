import asyncio
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
import logging
import threading
import time
from typing import Any, AsyncIterator

from app.mcp_client import DeviceMCPClient

logger = logging.getLogger(__name__)

MAX_EVENT_HISTORY = 250


@dataclass
class ActiveSession:
    """Live metadata and MCP handle for a connected ESP32 WebSocket session."""

    session_id: str
    device_id: str
    memory_key: str
    client_ip: str
    mcp_client: DeviceMCPClient
    connected_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    last_seen_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    started_monotonic: float = field(default_factory=time.monotonic)
    mcp_enabled: bool = False
    is_listening: bool = False
    turn_count: int = 0
    last_stt: str = ""
    last_reply: str = ""
    last_metrics: dict[str, Any] = field(default_factory=dict)

    def touch(self) -> None:
        self.last_seen_at = datetime.now().isoformat(timespec="seconds")

    def to_dict(self) -> dict[str, Any]:
        tools = [
            {
                "original_name": t.original_name,
                "sanitized_name": t.sanitized_name,
                "description": t.description,
                "input_schema": t.input_schema,
            }
            for t in self.mcp_client.tools
        ]
        return {
            "session_id": self.session_id,
            "device_id": self.device_id,
            "memory_key": self.memory_key,
            "client_ip": self.client_ip,
            "connected_at": self.connected_at,
            "last_seen_at": self.last_seen_at,
            "uptime_s": int(time.monotonic() - self.started_monotonic),
            "mcp_enabled": self.mcp_enabled,
            "mcp_ready": self.mcp_client.is_ready,
            "stm32_degraded": self.mcp_client.stm32_degraded,
            "last_recovery_message": self.mcp_client.last_recovery_message,
            "last_proposal_result": self.mcp_client.last_proposal_result,
            "server_info": self.mcp_client.server_info,
            "pending_mcp_calls": self.mcp_client.pending_count,
            "is_listening": self.is_listening,
            "turn_count": self.turn_count,
            "last_stt": self.last_stt,
            "last_reply": self.last_reply,
            "last_metrics": self.last_metrics,
            "tool_count": len(tools),
            "tools": tools,
        }


class SessionRegistry:
    """Thread-safe registry for active ESP32 connections and live SSE dashboard events."""

    def __init__(self, max_events: int = MAX_EVENT_HISTORY) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, ActiveSession] = {}
        self._events: deque[dict[str, Any]] = deque(maxlen=max_events)
        self._subscribers: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = set()
        self._next_event_id = 1
        self.server_started_at: float = time.monotonic()
        self.server_started_iso: str = datetime.now().isoformat(timespec="seconds")

    def mark_server_started(self) -> None:
        with self._lock:
            self.server_started_at = time.monotonic()
            self.server_started_iso = datetime.now().isoformat(timespec="seconds")

    def server_uptime_s(self) -> int:
        return int(time.monotonic() - self.server_started_at)

    def register(self, session: ActiveSession) -> None:
        with self._lock:
            self._sessions[session.session_id] = session

    def unregister(self, session_id: str) -> ActiveSession | None:
        with self._lock:
            return self._sessions.pop(session_id, None)

    def get(self, session_id: str) -> ActiveSession | None:
        with self._lock:
            return self._sessions.get(session_id)

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._lock:
            return [s.to_dict() for s in self._sessions.values()]

    def active_count(self) -> int:
        with self._lock:
            return len(self._sessions)

    def emit(
        self,
        category: str,
        message: str,
        level: str = "info",
        session_id: str | None = None,
        device_id: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            event = {
                "id": self._next_event_id,
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "category": category,
                "level": level,
                "session_id": session_id,
                "device_id": device_id,
                "message": message,
                "data": data or {},
            }
            self._next_event_id += 1
            self._events.append(event)
            subscribers = list(self._subscribers)

        for loop, queue in subscribers:
            if loop.is_closed():
                continue
            try:
                loop.call_soon_threadsafe(self._enqueue_nowait, queue, event)
            except RuntimeError:
                pass
        return event

    @staticmethod
    def _enqueue_nowait(queue: asyncio.Queue[dict[str, Any]], event: dict[str, Any]) -> None:
        if queue.full():
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            pass

    def recent_events(self, limit: int = 80) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._events)
        return items[-max(1, min(limit, MAX_EVENT_HISTORY)) :]

    async def subscribe(self) -> AsyncIterator[dict[str, Any]]:
        """Yield live events as they arrive for an SSE consumer."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        entry = (loop, queue)
        with self._lock:
            self._subscribers.add(entry)
        try:
            while True:
                event = await queue.get()
                yield event
        finally:
            with self._lock:
                self._subscribers.discard(entry)


session_registry = SessionRegistry()


def install_windows_loop_filter(loop: asyncio.AbstractEventLoop) -> None:
    """Suppress benign WinError 10053/10054 noise from ProactorBasePipeTransport cleanup."""
    if getattr(loop, "_myserver_win_filter_installed", False):
        return

    previous_handler = loop.get_exception_handler()

    def _filtered_handler(
        target_loop: asyncio.AbstractEventLoop,
        context: dict[str, Any],
    ) -> None:
        exc = context.get("exception")
        message = str(context.get("message", ""))
        if (
            isinstance(exc, (ConnectionAbortedError, ConnectionResetError))
            and getattr(exc, "winerror", None) in (10053, 10054)
            and "_call_connection_lost" in message
        ):
            logger.debug("Suppressed benign Windows socket cleanup error: %s", exc)
            return
        if previous_handler is not None:
            previous_handler(target_loop, context)
        else:
            target_loop.default_exception_handler(context)

    loop.set_exception_handler(_filtered_handler)
    setattr(loop, "_myserver_win_filter_installed", True)
