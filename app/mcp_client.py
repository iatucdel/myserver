import asyncio
from app.channel_registry import ChannelRegistry, decode
import time
from dataclasses import dataclass, field
import json
import logging
import re
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)

MCP_PROTOCOL_VERSION = "2024-11-05"
DEFAULT_DISCOVERY_TIMEOUT_S = 10.0
DEFAULT_CALL_TIMEOUT_S = 15.0
LONG_CALL_TIMEOUT_S = 25.0
_LONG_TIMEOUT_TOOLS = frozenset({"stm32_config_channel", "stm32_set_pin"})
MAX_TOOLS_LIST_PAGES = 20

_INVALID_TOOL_CHARS = re.compile(r"[^a-zA-Z0-9_-]+")
_GEMINI_ALLOWED_SCHEMA_KEYS = {
    "type",
    "description",
    "properties",
    "required",
    "enum",
    "items",
    "minimum",
    "maximum",
    "nullable",
}


def _sanitize_schema_for_gemini(schema: dict[str, Any]) -> dict[str, Any]:
    """Recursively strip JSON Schema keys unsupported by Gemini functionDeclarations."""
    if not isinstance(schema, dict):
        return {}

    cleaned: dict[str, Any] = {}
    enum_values: list[Any] | None = None
    for key, value in schema.items():
        if key not in _GEMINI_ALLOWED_SCHEMA_KEYS:
            continue

        if key == "enum" and isinstance(value, list):
            enum_values = value
        elif key == "type":
            if isinstance(value, list):
                non_null = [v for v in value if v != "null"]
                if non_null:
                    cleaned["type"] = non_null[0]
                if "null" in value:
                    cleaned["nullable"] = True
            elif isinstance(value, str):
                cleaned["type"] = value
        elif key == "properties" and isinstance(value, dict):
            cleaned_props: dict[str, Any] = {}
            for prop_name, prop_schema in value.items():
                if isinstance(prop_schema, dict):
                    cleaned_props[prop_name] = _sanitize_schema_for_gemini(prop_schema)
            cleaned["properties"] = cleaned_props
        elif key == "items" and isinstance(value, dict):
            cleaned["items"] = _sanitize_schema_for_gemini(value)
        elif key == "required" and isinstance(value, list):
            cleaned["required"] = [str(item) for item in value]
        else:
            cleaned[key] = value

    if enum_values:
        if cleaned.get("type") in (None, "string") and all(isinstance(v, str) for v in enum_values):
            cleaned["enum"] = list(enum_values)
        else:
            allowed_note = f"(allowed: {', '.join(str(v) for v in enum_values)})"
            existing_desc = str(cleaned.get("description") or "").strip()
            cleaned["description"] = f"{existing_desc} {allowed_note}".strip()

    if "required" in cleaned:
        props = cleaned.get("properties")
        if isinstance(props, dict) and props:
            filtered_req = [r for r in cleaned["required"] if r in props]
            if filtered_req:
                cleaned["required"] = filtered_req
            else:
                cleaned.pop("required", None)
        else:
            cleaned.pop("required", None)

    return cleaned


class MCPCallError(RuntimeError):
    """Raised when a Device-Side MCP JSON-RPC request fails, times out, or returns isError."""


@dataclass(frozen=True)
class MCPTool:
    """Normalized metadata for a tool discovered from an ESP32 device."""

    original_name: str
    sanitized_name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=lambda: {"type": "object", "properties": {}})

    def to_openai_schema(self) -> dict[str, Any]:
        """Return OpenAI/canonical function-calling tool definition."""
        return {
            "type": "function",
            "function": {
                "name": self.sanitized_name,
                "description": self.description,
                "parameters": self.input_schema,
            },
        }

    def to_gemini_declaration(self) -> dict[str, Any]:
        """Return Gemini functionDeclarations entry compatible with generateContent API."""
        decl: dict[str, Any] = {
            "name": self.sanitized_name,
            "description": self.description or self.original_name,
        }
        sanitized = _sanitize_schema_for_gemini(self.input_schema)
        if isinstance(sanitized.get("properties"), dict) and sanitized["properties"]:
            if "type" not in sanitized:
                sanitized["type"] = "object"
            decl["parameters"] = sanitized
        return decl


def sanitize_tool_name(name: str) -> str:
    """Convert dotted/special MCP tool names (e.g. self.board.set_volume) to LLM-safe names."""
    sanitized = _INVALID_TOOL_CHARS.sub("_", name.strip()).strip("_")
    if not sanitized:
        return "tool"
    if not (sanitized[0].isalpha() or sanitized[0] == "_"):
        sanitized = f"t_{sanitized}"
    return sanitized[:64]


def _extract_content_text(result: Any) -> str:
    """Extract text content from an MCP tools/call result payload."""
    if not isinstance(result, dict):
        return str(result)
    content = result.get("content")
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            elif isinstance(item, dict):
                parts.append(json.dumps(item, ensure_ascii=False))
            else:
                parts.append(str(item))
        return "\n".join(p for p in parts if p).strip()
    return json.dumps(result, ensure_ascii=False)


class DeviceMCPClient:
    """Per-WebSocket-session JSON-RPC 2.0 MCP client for ESP32-S3 / STM32 devices."""

    def __init__(
        self,
        session_id: str,
        send_json: Callable[[dict[str, Any]], Awaitable[None]],
        on_stm32_recovery: Callable[[str], Awaitable[None]] | None = None,
        on_stm32_proposal_result: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    ) -> None:
        self.session_id = session_id
        self._send_json = send_json
        self._on_stm32_recovery = on_stm32_recovery
        self._on_stm32_proposal_result = on_stm32_proposal_result

        self._next_id: int = 1
        self._pending_calls: dict[int, asyncio.Future[Any]] = {}
        self._tools: dict[str, MCPTool] = {}  # keyed by original_name
        self._sanitized_to_original: dict[str, str] = {}
        self._closed: bool = False

        self.registry = ChannelRegistry()
        self.is_ready: bool = False
        self.server_info: dict[str, Any] = {}
        self.stm32_degraded: bool = False
        self.last_recovery_message: str | None = None
        self._proposal_lock = asyncio.Lock()
        self._pending: tuple[int, int | None, float] | None = None
        self.last_proposal_result: dict[str, Any] | None = None
        self.has_unseen_proposal_result: bool = False

    @property
    def tools(self) -> list[MCPTool]:
        return list(self._tools.values())

    @property
    def pending_count(self) -> int:
        return len(self._pending_calls)

    def resolve_original_name(self, name: str) -> str:
        """Resolve either a sanitized LLM tool name or an original ESP32 tool name."""
        if name in self._tools:
            return name
        if name in self._sanitized_to_original:
            return self._sanitized_to_original[name]
        return name

    def get_tool(self, name: str) -> MCPTool | None:
        """Look up a registered MCPTool by original or sanitized name."""
        original = self.resolve_original_name(name)
        return self._tools.get(original)

    def get_tools_for_llm(self) -> list[dict[str, Any]]:
        """Return all discovered device tools formatted for OpenAI-compatible function calling."""
        return [tool.to_openai_schema() for tool in self._tools.values()]

    def get_tools_for_gemini(self) -> list[dict[str, Any]]:
        """Return all discovered device tools formatted for Gemini functionDeclarations."""
        return [tool.to_gemini_declaration() for tool in self._tools.values()]

    async def _send_request(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        timeout: float = DEFAULT_CALL_TIMEOUT_S,
    ) -> Any:
        if self._closed:
            raise MCPCallError("MCP client is closed")

        req_id = self._next_id
        self._next_id += 1

        loop = asyncio.get_running_loop()
        fut: asyncio.Future[Any] = loop.create_future()
        self._pending_calls[req_id] = fut

        envelope = {
            "session_id": self.session_id,
            "type": "mcp",
            "payload": {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": method,
                "params": params if params is not None else {},
            },
        }

        try:
            await self._send_json(envelope)
            return await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError as exc:
            raise MCPCallError(
                f"MCP request '{method}' (id={req_id}) timed out after {timeout:.1f}s"
            ) from exc
        finally:
            self._pending_calls.pop(req_id, None)

    def _register_tool(self, raw_tool: dict[str, Any]) -> None:
        original_name = str(raw_tool.get("name", "")).strip()
        if not original_name:
            return
        base_sanitized = sanitize_tool_name(original_name)
        sanitized = base_sanitized
        suffix = 2
        while (
            sanitized in self._sanitized_to_original
            and self._sanitized_to_original[sanitized] != original_name
        ):
            sanitized = f"{base_sanitized[:60]}_{suffix}"
            suffix += 1

        input_schema = raw_tool.get("inputSchema")
        if not isinstance(input_schema, dict):
            input_schema = {"type": "object", "properties": {}}

        tool = MCPTool(
            original_name=original_name,
            sanitized_name=sanitized,
            description=str(raw_tool.get("description", "")).strip(),
            input_schema=input_schema,
        )
        self._tools[original_name] = tool
        self._sanitized_to_original[sanitized] = original_name

    async def discover_tools(
        self,
        with_user_tools: bool = False,
        timeout: float = DEFAULT_DISCOVERY_TIMEOUT_S,
    ) -> list[MCPTool]:
        """Run MCP initialize followed by paginated tools/list discovery."""
        init_result = await self._send_request(
            method="initialize",
            params={
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
            },
            timeout=timeout,
        )
        if isinstance(init_result, dict):
            self.server_info = init_result.get("serverInfo", {}) or {}

        self._tools.clear()
        self._sanitized_to_original.clear()

        cursor = ""
        seen_cursors: set[str] = set()

        for _ in range(MAX_TOOLS_LIST_PAGES):
            list_result = await self._send_request(
                method="tools/list",
                params={"cursor": cursor, "withUserTools": with_user_tools},
                timeout=timeout,
            )
            if not isinstance(list_result, dict):
                break

            raw_tools = list_result.get("tools") or []
            if isinstance(raw_tools, list):
                for raw_tool in raw_tools:
                    if isinstance(raw_tool, dict):
                        self._register_tool(raw_tool)

            next_cursor = list_result.get("nextCursor")
            if not next_cursor or not isinstance(next_cursor, str):
                break
            if next_cursor in seen_cursors:
                logger.warning(
                    "Session %s | Duplicate MCP tools/list cursor %r detected, stopping pagination",
                    self.session_id,
                    next_cursor,
                )
                break
            seen_cursors.add(next_cursor)
            cursor = next_cursor

        self.is_ready = True
        logger.info(
            "Session %s | MCP discovery complete: %d tools (%s)",
            self.session_id,
            len(self._tools),
            ", ".join(self._tools.keys()),
        )
        return self.tools

    @property
    def proposal_pending(self) -> bool:
        if self._pending and time.monotonic() >= self._pending[2]:
            self._pending = None
        return self._pending is not None

    async def call_tool(
        self, name: str, arguments: dict[str, Any] | None = None, timeout: float | None = None,
    ) -> str:
        original = self.resolve_original_name(name)
        args = arguments or {}
        if original != "stm32_config_channel":
            invalidates = original == "stm32_control_datalogger" and args.get("action") in (
                "disable_channel", "reset_mcu", "factory_reset"
            )
            epoch = self.registry.epoch
            try:
                text = await self._call_tool(name, arguments, timeout)
            finally:
                if invalidates:
                    self.registry.clear()
            if original == "stm32_get_channel_config" and epoch == self.registry.epoch:
                self.registry.remember(args.get("channel_id"), decode(text))
            return text
        async with self._proposal_lock:
            if self.proposal_pending:
                raise MCPCallError("Đang chờ xác nhận cấu hình tại STM32. Không gửi chồng đề xuất.")
            previous = self.last_proposal_result
            try:
                text = await self._call_tool(name, arguments, timeout)
            finally:
                self.registry.clear()
            try:
                result = json.loads(text)
            except (ValueError, TypeError):
                return text
            if isinstance(result, dict) and result.get("pending_confirmation") is True:
                ch = (arguments or {}).get("channel_id")
                seq = result.get("sequence_id")
                latest = self.last_proposal_result
                if not (latest and latest is not previous and latest.get("channel_id") == ch
                        and (seq is None or latest.get("sequence_id") == seq)):
                    self._pending = (ch, seq, time.monotonic() + 60)
            return text

    async def _call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> str:
        """Invoke a device MCP tool by original or sanitized name and return text output."""
        original_name = self.resolve_original_name(name)
        effective_timeout = (
            timeout
            if timeout is not None
            else (LONG_CALL_TIMEOUT_S if original_name in _LONG_TIMEOUT_TOOLS else DEFAULT_CALL_TIMEOUT_S)
        )
        result = await self._send_request(
            method="tools/call",
            params={
                "name": original_name,
                "arguments": arguments if arguments is not None else {},
            },
            timeout=effective_timeout,
        )
        text = _extract_content_text(result)
        if isinstance(result, dict) and result.get("isError") is True:
            raise MCPCallError(text or f"Tool '{original_name}' returned isError=true")
        return text

    async def handle_incoming(self, payload: dict[str, Any]) -> None:
        """Dispatch an incoming WebSocket `type: mcp` payload from ESP32."""
        if "stm32_recovery" in payload:
            msg = str(payload["stm32_recovery"])
            self.stm32_degraded = True
            self.registry.clear()
            self.last_recovery_message = msg
            logger.warning("Session %s | Proactive STM32 recovery alert: %s", self.session_id, msg)
            if self._on_stm32_recovery is not None:
                await self._on_stm32_recovery(msg)
            return

        if isinstance(payload.get("stm32_proposal_result"), dict):
            result_dict = dict(payload["stm32_proposal_result"])
            if self.proposal_pending:
                channel, seq, _ = self._pending
                if result_dict.get("channel_id") != channel or (
                    seq is not None and result_dict.get("sequence_id") != seq
                ):
                    logger.warning("Ignoring mismatched 0x93 for session %s", self.session_id)
                    return
                self._pending = None
            elif result_dict == self.last_proposal_result:
                return
            self.last_proposal_result = result_dict
            self.registry.clear()
            self.has_unseen_proposal_result = True
            logger.info(
                "Session %s | Proactive STM32 0x93 proposal result: %s",
                self.session_id,
                result_dict,
            )
            if self._on_stm32_proposal_result is not None:
                await self._on_stm32_proposal_result(result_dict)
            return

        req_id = payload.get("id")
        if not isinstance(req_id, int):
            logger.debug(
                "Session %s | Ignoring MCP message without integer id: %r",
                self.session_id,
                payload,
            )
            return

        fut = self._pending_calls.pop(req_id, None)
        if fut is None or fut.done():
            logger.debug(
                "Session %s | Ignoring late/unmatched MCP response for id=%s",
                self.session_id,
                req_id,
            )
            return

        if "error" in payload and payload["error"] is not None:
            err = payload["error"]
            err_msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
            fut.set_exception(MCPCallError(err_msg))
            return

        fut.set_result(payload.get("result", {}))

    def close(self, reason: str = "WebSocket closed") -> None:
        """Abort all in-flight MCP calls cleanly when the WebSocket closes."""
        self._closed = True
        self.registry.clear()
        pending = list(self._pending_calls.values())
        self._pending_calls.clear()
        for fut in pending:
            if not fut.done():
                fut.set_exception(MCPCallError(reason))
