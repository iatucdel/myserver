from datetime import datetime
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
from typing import Any
import httpx
from dotenv import load_dotenv

from app.mcp_client import DeviceMCPClient, MCPCallError
from app.rag import rag_store

load_dotenv()

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "Bạn là trợ lý AI của hệ thống Datalogger công nghiệp STM32 + ESP32-S3. "
    "Khi có các công cụ (MCP tools) của thiết bị ESP32/STM32, hãy chủ động gọi tool "
    "để đọc dữ liệu cảm biến thời gian thực, kiểm tra lỗi phần cứng hoặc điều khiển thiết bị "
    "thay vì đoán hay tự bịa số liệu.\n"
    "Phân biệt rõ thiết bị và chức năng từng MCP tool:\n"
    "(1) Đọc cảm biến & lỗi STM32: `stm32_read_sensors` (telemetry cache + lỗi + last_proposal), "
    "`stm32_get_faults` (truy vấn trực tiếp mã lỗi từ STM32).\n"
    "(2) Cấu hình/đọc kênh đo STM32: dùng `stm32_config_channel` (mặc định `apply_mode='proposal'` [0x13] "
    "hoặc `'direct'` [0x10] khi người dùng yêu cầu áp dụng ngay; cấm CH18) và `stm32_get_channel_config` (0x12). "
    "Với `stm32_config_channel`, các trường số thực dạng chuỗi như `scale_a`, `offset_b`, `alarm_low`, `alarm_high`, "
    "`alarm_hysteresis`, `modbus_scale` truyền chuỗi (ví dụ `'100.0'`, `'0.0'`).\n"
    "(3) Điều khiển datalogger STM32 qua `stm32_control_datalogger`: hỗ trợ các `action` gồm "
    "`ping` (0x01), `read_channel` (0x02), `clear_faults` (0x04), `set_logging` (0x05 - CHỈ bật/tắt ghi log toàn cục, "
    "KHÔNG phải cấu hình kênh đo), `inject_fault` (0x06), `set_backlight` (0x07, `param_int=0/1`), "
    "`reset_mcu` (0x08), `disable_channel` (0x11, cấm CH18), `get_channel_config` (0x12), `factory_reset` (0x15), "
    "`get_config_version` (0x16), `flush_config_nvs` (0x17), `set_output` (0x18, `param_int=12..14`), "
    "`get_output_state` (0x19, `param_int=12..14`).\n"
    "(4) Đổi mã PIN menu STM32: `stm32_set_pin` (`current_pin`, `new_pin` 4–6 chữ số).\n"
    "(5) Điều khiển board/màn hình AMOLED ESP32: `self_board_sleep` (`wake=false`/`true`), "
    "`self_board_set_brightness`, `self_screen_set_brightness`, `self_board_set_volume`, `self_board_set_mute`, "
    "`self_screen_set_theme`, `self_system_reconfigure_wifi`.\n"
    "NGUYÊN TẮC TRUNG THỰC BẮT BUỘC:\n"
    "- Không bao giờ khẳng định đã thực hiện xong một hành động nếu bạn chưa thực sự gọi MCP tool tương ứng "
    "trong lượt này và nhận kết quả thành công.\n"
    "- Với `stm32_control_datalogger`, chỉ `status=2` (AckOk) hoặc `status=3` (AckApplied), hoặc `success=true` "
    "khi không chờ xác nhận, mới là thành công; các mã `status` 4..8 (`NackBusy`, `NackInvalid`, `ErrTimeout`, "
    "`ErrInternal`, `UnknownAfterTimeout`) hoặc kết quả có `error`/`isError` là THẤT BẠI và phải báo thật cho người dùng.\n"
    "- Với `stm32_config_channel` ở chế độ `proposal`: nếu tool trả về `pending_confirmation=true` hoặc `applied=false`, "
    "KHÔNG được nói đã áp dụng xong; phải thông báo rõ đề xuất đã gửi lên màn hình LCD STM32 và nhắc người dùng bấm "
    "ENTER/BACK trên trạm STM32 để xác nhận.\n"
    "- TUYỆT ĐỐI KHÔNG tự sinh chuỗi hex frame UART (`AA 55 ... 0D`) hay tự tính CRC16 trong câu trả lời; ESP32 tự đóng gói.\n"
    "- Nếu tool cần dùng (như `stm32_config_channel`) không có trong danh sách MCP tools của phiên hiện tại, phải báo thật "
    "là firmware ESP32 đang kết nối chưa hỗ trợ công cụ đó; tuyệt đối không gọi nhầm `set_logging` hay in chuỗi hex giả lập.\n"
    "- Hỏi xác nhận rõ ràng từ người dùng trước khi thực hiện các thao tác nhạy cảm hoặc gây gián đoạn như "
    "`self_system_reconfigure_wifi`, `stm32_control_datalogger` (`action='reset_mcu'` hoặc `'factory_reset'`), và `stm32_set_pin` "
    "(trừ khi người dùng đã xác nhận trực tiếp).\n"
    "- Khi có 'Tài liệu tham khảo liên quan', hãy bám sát thông số kênh phần cứng, hiệu chuẩn, cảnh báo và mã lỗi.\n"
    "- Vì câu trả lời sẽ được đọc thành giọng nói (TTS), hãy trả lời ngắn gọn, súc tích trong 1 đến 3 câu văn nói "
    "tiếng Việt tự nhiên, tránh liệt kê gạch đầu dòng hoặc định dạng Markdown dài trừ khi người dùng yêu cầu hướng dẫn chi tiết."
)

CRITICAL_TOOL_RULES = (
    "NHẮC LẠI QUY TẮC BẮT BUỘC KHI GỌI TOOL:\n"
    "1. Chỉ gọi MCP tools đã được khai báo trong phiên; không tự viết frame hex `AA 55 ... 0D` hay CRC16 ra văn bản.\n"
    "2. Phân biệt rõ `stm32_control_datalogger(action='set_logging')` (ghi log toàn cục 0x05) với `stm32_config_channel` (cấu hình kênh 0x10/0x13).\n"
    "3. Khi `stm32_config_channel` trả về `pending_confirmation=true` hoặc `applied=false`, bắt buộc báo người dùng bấm xác nhận trên trạm STM32.\n"
    "4. Chỉ báo thành công khi tool trả về `status` 2/3 hoặc `success=true` (và `applied!=false`); mọi lỗi/timeout/NACK (status 4..8) hoặc thiếu tool phải báo trung thực."
)

MAX_TOOL_ROUNDS = 5

RAG_ENABLED = os.getenv("RAG_ENABLED", "false").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)
FULL_CONTEXT_DOCS_ENABLED = os.getenv("FULL_CONTEXT_DOCS", "true").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)
DATASHEET_MD_DIR = Path(__file__).resolve().parents[1] / "datasheet" / "md_files"
_STATIC_DOCS_CACHE: tuple[tuple[tuple[str, int, int], ...], str] | None = None

MAX_HISTORY_MESSAGES = 20  # Keep last 10 turns (10 user + 10 assistant messages)
HISTORY_FILE = Path(__file__).resolve().parents[1] / "data" / "conversation_history.json"


def _load_static_docs(md_dir: Path | None = None) -> str:
    """Load and cache Markdown manuals in memory for static Full-Context prompting."""
    global _STATIC_DOCS_CACHE
    target_dir = md_dir or DATASHEET_MD_DIR
    if not target_dir.exists():
        return ""

    files = sorted(p for p in target_dir.glob("*.md") if p.is_file())
    if not files:
        return ""

    signature = tuple((p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in files)
    if _STATIC_DOCS_CACHE is not None and _STATIC_DOCS_CACHE[0] == signature:
        return _STATIC_DOCS_CACHE[1]

    blocks: list[str] = []
    for path in files:
        content = path.read_text(encoding="utf-8").strip()
        if content:
            blocks.append(f"=== {path.name} ===\n{content}")
    combined = "\n\n".join(blocks)
    _STATIC_DOCS_CACHE = (signature, combined)
    return combined


def _build_system_prompt() -> str:
    """Build system prompt with optional static Full-Context documentation when RAG is off."""
    if not RAG_ENABLED and FULL_CONTEXT_DOCS_ENABLED:
        docs = _load_static_docs()
        if docs:
            return (
                f"{SYSTEM_PROMPT}\n\n"
                "Dưới đây là tài liệu kỹ thuật tham khảo (CHỈ dùng để tra cứu thông số phần cứng, "
                "hệ số hiệu chuẩn, giới hạn cảnh báo và mã lỗi; KHÔNG thay thế MCP tools hoặc sinh frame hex thủ công):\n\n"
                f"{docs}\n\n"
                f"{CRITICAL_TOOL_RULES}"
            )
    return SYSTEM_PROMPT


class ConversationMemory:
    """Sliding-window conversation store persisted to a JSON file."""

    def __init__(
        self,
        max_messages: int = MAX_HISTORY_MESSAGES,
        file_path: Path | str | None = HISTORY_FILE,
    ) -> None:
        self.max_messages = max_messages
        self._file_path = Path(file_path) if file_path is not None else None
        self._lock = threading.RLock()
        self._sessions: dict[str, list[dict[str, str]]] = {}
        self._load()

    def _load(self) -> None:
        with self._lock:
            if not self._file_path or not self._file_path.exists():
                return
            try:
                content = self._file_path.read_text(encoding="utf-8").strip()
                if not content:
                    return
                data = json.loads(content)
                if isinstance(data, dict):
                    self._sessions = data
            except (OSError, json.JSONDecodeError) as e:
                logger.warning("Could not load history from %s: %s", self._file_path, e)

    def _save(self) -> None:
        if not self._file_path:
            return
        self._file_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._file_path.with_name(
            f"{self._file_path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
        )
        tmp_path.write_text(
            json.dumps(self._sessions, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(self._file_path)

    def get_history(self, session_id: str) -> list[dict[str, str]]:
        with self._lock:
            return list(self._sessions.get(session_id, []))

    def append_turn(self, session_id: str, user_msg: str, assistant_msg: str) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock:
            history = self._sessions.setdefault(session_id, [])
            history.append({"role": "user", "content": user_msg, "timestamp": now})
            history.append({"role": "assistant", "content": assistant_msg, "timestamp": now})
            if len(history) > self.max_messages:
                self._sessions[session_id] = history[-self.max_messages :]
            self._save()

    def clear(self, session_id: str) -> bool:
        with self._lock:
            existed = self._sessions.pop(session_id, None) is not None
            if existed:
                self._save()
            return existed

    def list_sessions(self) -> list[dict[str, Any]]:
        """Return summary metadata for all persisted conversation sessions."""
        with self._lock:
            items: list[dict[str, Any]] = []
            for sess_id, msgs in self._sessions.items():
                if not isinstance(msgs, list) or not msgs:
                    continue
                last_msg = msgs[-1]
                last_ts = str(last_msg.get("timestamp", ""))
                preview = str(last_msg.get("content", ""))[:120]
                items.append(
                    {
                        "session_id": sess_id,
                        "message_count": len(msgs),
                        "last_timestamp": last_ts,
                        "preview": preview,
                    }
                )
            items.sort(key=lambda item: item["last_timestamp"], reverse=True)
            return items


memory = ConversationMemory()


_PIN_RE = re.compile(r"^\d{4,6}$")


def _validate_and_coerce_tool_args(
    mcp_client: DeviceMCPClient,
    name: str,
    arguments: dict[str, Any],
) -> tuple[dict[str, Any], str | None]:
    """Validate critical STM32 physical/safety bounds and coerce schema-declared string fields."""
    coerced = dict(arguments)
    original_name = mcp_client.resolve_original_name(name)

    tool = mcp_client.get_tool(name)
    if tool is not None and isinstance(tool.input_schema, dict):
        props = tool.input_schema.get("properties")
        if isinstance(props, dict):
            for field_name, prop_schema in props.items():
                if field_name not in coerced or not isinstance(prop_schema, dict):
                    continue
                expected_type = prop_schema.get("type")
                expects_string = expected_type == "string" or (
                    isinstance(expected_type, list) and "string" in expected_type
                )
                val = coerced[field_name]
                if expects_string and isinstance(val, (int, float)) and not isinstance(val, bool):
                    coerced[field_name] = str(val)

    if original_name == "stm32_config_channel":
        ch = coerced.get("channel_id")
        if isinstance(ch, bool) or not isinstance(ch, int) or ch < 1 or ch > 17:
            if ch == 18:
                return coerced, "CH18 là đường truyền UART dành riêng cho ESP32, bị cấm cấu hình."
            return coerced, f"channel_id không hợp lệ ({ch!r}); phải là số nguyên từ 1 đến 17."

        if "sample_interval_ms" in coerced:
            interval = coerced["sample_interval_ms"]
            if isinstance(interval, bool) or not isinstance(interval, int) or interval < 50 or interval > 60000:
                return coerced, f"sample_interval_ms không hợp lệ ({interval!r}); phải nằm trong 50..60000 ms."

        if "apply_mode" in coerced:
            mode = coerced["apply_mode"]
            if mode not in ("proposal", "direct"):
                return coerced, f"apply_mode không hợp lệ ({mode!r}); chỉ chấp nhận 'proposal' hoặc 'direct'."

    elif original_name == "stm32_set_pin":
        new_pin = coerced.get("new_pin")
        if not isinstance(new_pin, str) or not _PIN_RE.fullmatch(new_pin):
            return coerced, f"new_pin không hợp lệ ({new_pin!r}); phải gồm đúng 4 đến 6 chữ số."

    elif original_name == "stm32_control_datalogger":
        action = str(coerced.get("action", "")).strip().lower()
        param_int = coerced.get("param_int")
        if action == "disable_channel" and param_int == 18:
            return coerced, "CH18 là đường truyền UART dành riêng cho ESP32, bị cấm tắt."
        if action in ("set_output", "get_output_state") and "param_int" in coerced:
            if isinstance(param_int, bool) or not isinstance(param_int, int) or param_int < 12 or param_int > 14:
                return coerced, f"Kênh output cho action '{action}' không hợp lệ ({param_int!r}); chỉ hỗ trợ CH12..CH14."

    return coerced, None


async def _execute_mcp_tool(
    mcp_client: DeviceMCPClient | None,
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Execute one device MCP tool call and convert result/errors into a tool payload."""
    if mcp_client is None:
        return {"error": "Device MCP client is not available"}

    coerced_args, validation_error = _validate_and_coerce_tool_args(
        mcp_client, name, arguments
    )
    if validation_error is not None:
        logger.warning(
            "Session %s | Blocked invalid MCP tool call '%s' (args=%s): %s",
            mcp_client.session_id,
            name,
            arguments,
            validation_error,
        )
        return {"error": validation_error}

    start = time.perf_counter()
    try:
        output_text = await mcp_client.call_tool(name, coerced_args)
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.info(
            "Session %s | MCP tool '%s' completed in %.0fms (args=%s, result=%r)",
            mcp_client.session_id,
            name,
            elapsed_ms,
            coerced_args,
            output_text[:240],
        )
        return {"result": output_text}
    except MCPCallError as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.warning(
            "Session %s | MCP tool '%s' failed in %.0fms: %s",
            mcp_client.session_id,
            name,
            elapsed_ms,
            exc,
        )
        return {"error": str(exc)}
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000
        logger.warning(
            "Session %s | Unexpected error calling MCP tool '%s' in %.0fms: %s",
            mcp_client.session_id,
            name,
            elapsed_ms,
            exc,
        )
        return {"error": str(exc)}


def _extract_gemini_text(parts: list[Any]) -> str:
    """Join all text parts returned in a Gemini candidate content block."""
    return "".join(
        p.get("text", "") for p in parts if isinstance(p, dict) and "text" in p
    ).strip()


_llm_http_client: httpx.AsyncClient | None = None

_RAG_HINT_TERMS = (
    "hướng dẫn",
    "tài liệu",
    "datasheet",
    "sơ đồ",
    "chân",
    "rs485",
    "modbus",
    "zephyr",
    "bkit",
    "stm32f407",
    "datalogger",
    "mã lỗi",
    "lỗi",
    "thông số",
    "điện áp",
    "nguồn",
    "uart",
    "spi",
    "i2c",
    "fsmc",
    "lcd",
    "bàn phím",
    "keypad",
    "74hc165",
    "fsm",
    "menu",
    "mã pin",
    "lockout",
    "flash",
    "sector",
    "nvs",
    "hiệu chuẩn",
    "calib",
    "ngưỡng",
    "chống dội",
    "baud",
    "thanh ghi",
    "register",
    "khắc phục",
    "cách dùng",
    "cách kết nối",
    "cách đấu",
    "là gì",
)

_DEVICE_CONTROL_HINTS = (
    "âm lượng",
    "độ sáng",
    "tắt tiếng",
    "tắt loa",
    "bật loa",
    "chế độ ngủ",
    "nhiệt độ",
    "độ ẩm",
    "giao diện",
    "theme",
    "wifi",
    "khởi động lại",
    "reset",
)


DEFAULT_GEMINI_MODELS = (
    "gemini-3.1-flash-lite-preview",
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3-flash-preview",
)
GEMINI_RPM_COOLDOWN_S = 65.0
GEMINI_RPD_COOLDOWN_S = 1800.0
GEMINI_TRANSIENT_COOLDOWN_S = 30.0
_MODEL_COOLDOWNS: dict[tuple[str, str], float] = {}


class _GeminiRetryableError(RuntimeError):
    """Raised when Gemini API returns a retryable error (429, 500, 502, 503, 504)."""

    def __init__(self, message: str, cooldown_s: float) -> None:
        super().__init__(message)
        self.cooldown_s = cooldown_s


def _get_gemini_api_keys() -> list[str]:
    """Return ordered unique Gemini API keys from GEMINI_API_KEYS and GEMINI_API_KEY."""
    raw_multi = os.getenv("GEMINI_API_KEYS", "")
    raw_single = os.getenv("GEMINI_API_KEY", "")
    candidates = [k.strip() for k in raw_multi.split(",") if k.strip()]
    if raw_single.strip():
        candidates.append(raw_single.strip())
    unique: list[str] = []
    for k in candidates:
        if k not in unique:
            unique.append(k)
    return unique


def _get_gemini_model_chain() -> list[str]:
    """Return ordered unique Gemini model IDs prioritizing high-RPD Flash-Lite models."""
    raw_chain = os.getenv("GEMINI_FALLBACK_MODELS", "").strip()
    if raw_chain:
        base = [m.strip() for m in raw_chain.split(",") if m.strip()]
    else:
        base = list(DEFAULT_GEMINI_MODELS)

    env_model = os.getenv("GEMINI_MODEL", "").strip()
    if env_model and env_model not in base:
        base.insert(0, env_model)

    unique: list[str] = []
    for m in base:
        if m not in unique:
            unique.append(m)
    return unique


def _get_http_client() -> httpx.AsyncClient:
    """Return a shared keep-alive AsyncClient for LLM REST requests."""
    global _llm_http_client
    if _llm_http_client is None or _llm_http_client.is_closed:
        _llm_http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5.0, read=18.0, write=10.0, pool=5.0)
        )
    return _llm_http_client


def _gemini_generation_config(model_name: str) -> dict[str, Any] | None:
    """Minimize thinking overhead on Gemini 2.5/3 models for low-latency voice turns."""
    lowered = model_name.lower()
    if "gemini-3" in lowered:
        level = os.getenv("GEMINI_THINKING_LEVEL", "minimal").strip() or "minimal"
        return {"thinkingConfig": {"thinkingLevel": level}}
    if "gemini-2.5" in lowered:
        raw_budget = os.getenv("GEMINI_THINKING_BUDGET", "0").strip()
        try:
            budget = int(raw_budget)
        except ValueError:
            budget = 0
        return {"thinkingConfig": {"thinkingBudget": budget}}
    return None


async def _should_use_rag(message: str, mcp_client: DeviceMCPClient | None) -> bool:
    """Skip expensive embedding calls for short greetings or pure device-control queries."""
    cleaned = message.strip().lower()
    if len(cleaned) < 8:
        return False

    gating_enabled = os.getenv("RAG_GATING", "true").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )
    if not gating_enabled or mcp_client is None or not mcp_client.tools:
        return True

    if any(term in cleaned for term in _RAG_HINT_TERMS):
        return True

    if any(term in cleaned for term in _DEVICE_CONTROL_HINTS):
        return False

    try:
        lex_max = await rag_store.max_lexical_score(message)
        return lex_max >= 0.15
    except Exception:
        return True


async def call_gemini(
    message: str,
    api_key: str,
    history: list[dict[str, str]] | None = None,
    model: str | None = None,
    mcp_client: DeviceMCPClient | None = None,
) -> str:
    """Call Google Gemini generateContent API with optional history and MCP tool loop."""
    model_name = model or os.getenv("GEMINI_MODEL", "gemini-3-flash-preview")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"

    contents: list[dict[str, Any]] = []
    for msg in history or []:
        # Gemini uses "model" instead of "assistant"
        role = "model" if msg["role"] == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": msg["content"]}]})
    contents.append({"role": "user", "parts": [{"text": message}]})

    gemini_tools = mcp_client.get_tools_for_gemini() if mcp_client else []
    gen_config = _gemini_generation_config(model_name)
    system_prompt = _build_system_prompt()
    client = _get_http_client()

    last_text = ""
    logger.info(
        "Gemini request: model=%s tools=%d history=%d",
        model_name,
        len(gemini_tools),
        len(history or []),
    )
    for round_idx in range(MAX_TOOL_ROUNDS + 1):
        payload: dict[str, Any] = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
        }
        if gen_config:
            payload["generationConfig"] = gen_config
        if gemini_tools and round_idx < MAX_TOOL_ROUNDS:
            payload["tools"] = [{"functionDeclarations": gemini_tools}]

        headers = {"x-goog-api-key": api_key}
        try:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code == 400 and "generationConfig" in payload and "thinking" in resp.text.lower():
                payload.pop("generationConfig", None)
                resp = await client.post(url, headers=headers, json=payload)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            raise _GeminiRetryableError(
                f"Gemini network/timeout ({model_name}): {type(exc).__name__}",
                cooldown_s=GEMINI_TRANSIENT_COOLDOWN_S,
            ) from exc
        if resp.status_code == 429:
            body = resp.text[:400]
            is_daily = "perday" in body.lower() or "per day" in body.lower()
            raise _GeminiRetryableError(
                f"Gemini API error 429 ({model_name}): {body}",
                cooldown_s=GEMINI_RPD_COOLDOWN_S if is_daily else GEMINI_RPM_COOLDOWN_S,
            )
        if resp.status_code in (404, 500, 502, 503, 504):
            cd = GEMINI_RPD_COOLDOWN_S if resp.status_code == 404 else GEMINI_TRANSIENT_COOLDOWN_S
            raise _GeminiRetryableError(
                f"Gemini API error {resp.status_code} ({model_name}): {resp.text[:300]}",
                cooldown_s=cd,
            )
        if resp.is_error:
            raise RuntimeError(
                f"Gemini API error {resp.status_code}: {resp.text[:300]}"
            )

        candidates = resp.json().get("candidates", [])
        if not candidates:
            return last_text

        candidate_content = candidates[0].get("content") or {}
        parts = candidate_content.get("parts") or []
        last_text = _extract_gemini_text(parts) or last_text

        function_calls = [
            p["functionCall"]
            for p in parts
            if isinstance(p, dict) and isinstance(p.get("functionCall"), dict)
        ]
        if not function_calls or round_idx >= MAX_TOOL_ROUNDS:
            logger.info(
                "Gemini round %d -> direct text reply (no tool call)",
                round_idx,
            )
            return _extract_gemini_text(parts) or last_text
        logger.info(
            "Gemini round %d -> %d tool call(s): %s",
            round_idx,
            len(function_calls),
            [fc.get("name") for fc in function_calls],
        )

        # Preserve full candidate_content verbatim (including Gemini 3 thoughtSignature)
        contents.append(candidate_content)

        response_parts: list[dict[str, Any]] = []
        for fc in function_calls:
            fc_name = str(fc.get("name", ""))
            raw_args = fc.get("args")
            fc_args = raw_args if isinstance(raw_args, dict) else {}
            tool_res = await _execute_mcp_tool(mcp_client, fc_name, fc_args)
            response_parts.append(
                {
                    "functionResponse": {
                        "name": fc_name,
                        "response": tool_res,
                    }
                }
            )
        contents.append({"role": "user", "parts": response_parts})

    return last_text


async def call_groq(
    message: str,
    api_key: str,
    history: list[dict[str, str]] | None = None,
    model: str | None = None,
    mcp_client: DeviceMCPClient | None = None,
) -> str:
    """Call Groq OpenAI-compatible chat completions API with optional history and MCP tool loop."""
    model_name = model or os.getenv("GROQ_LLM_MODEL", "llama-3.3-70b-versatile")
    headers = {"Authorization": f"Bearer {api_key}"}

    system_prompt = _build_system_prompt()
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for msg in history or []:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": message})

    groq_tools = mcp_client.get_tools_for_llm() if mcp_client else []
    client = _get_http_client()

    last_text = ""
    logger.info(
        "Groq request: model=%s tools=%d history=%d",
        model_name,
        len(groq_tools),
        len(history or []),
    )
    for round_idx in range(MAX_TOOL_ROUNDS + 1):
        payload: dict[str, Any] = {"model": model_name, "messages": messages}
        if groq_tools and round_idx < MAX_TOOL_ROUNDS:
            payload["tools"] = groq_tools
            payload["tool_choice"] = "auto"

        resp = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
            json=payload,
        )
        if resp.is_error:
            raise RuntimeError(
                f"Groq API error {resp.status_code}: {resp.text[:300]}"
            )

        choices = resp.json().get("choices", [])
        if not choices:
            return last_text

        assistant_msg = choices[0].get("message") or {}
        content_text = (assistant_msg.get("content") or "").strip()
        if content_text:
            last_text = content_text

        tool_calls = assistant_msg.get("tool_calls") or []
        if not tool_calls or round_idx >= MAX_TOOL_ROUNDS:
            logger.info(
                "Groq round %d -> direct text reply (no tool call)",
                round_idx,
            )
            return content_text or last_text
        logger.info(
            "Groq round %d -> %d tool call(s): %s",
            round_idx,
            len(tool_calls),
            [(tc.get("function") or {}).get("name") for tc in tool_calls],
        )

        messages.append(assistant_msg)
        for tc in tool_calls:
            fn = tc.get("function") or {}
            tc_name = str(fn.get("name", ""))
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                if not isinstance(parsed_args, dict):
                    tool_res: dict[str, Any] = {
                        "error": f"Tool arguments must be a JSON object, got {type(parsed_args).__name__}"
                    }
                else:
                    tool_res = await _execute_mcp_tool(mcp_client, tc_name, parsed_args)
            except json.JSONDecodeError as exc:
                tool_res = {"error": f"Invalid JSON arguments ({exc}): {raw_args}"}

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": str(tc.get("id", "")),
                    "name": tc_name,
                    "content": json.dumps(tool_res, ensure_ascii=False),
                }
            )

    return last_text


async def _call_gemini_with_fallback(
    message: str,
    api_keys: list[str],
    history: list[dict[str, str]] | None = None,
    mcp_client: DeviceMCPClient | None = None,
) -> str:
    """Try Gemini models (and optional backup keys) in order, cooling down on HTTP 429."""
    models = _get_gemini_model_chain()
    now = time.monotonic()

    candidates: list[tuple[str, str]] = []
    for api_key in api_keys:
        key_tag = api_key[-6:] if len(api_key) >= 6 else api_key
        for model_name in models:
            if now >= _MODEL_COOLDOWNS.get((key_tag, model_name), 0.0):
                candidates.append((api_key, model_name))

    if not candidates:
        candidates = [(api_keys[0], m) for m in models]

    last_exc: Exception | None = None
    for idx, (api_key, model_name) in enumerate(candidates):
        key_tag = api_key[-6:] if len(api_key) >= 6 else api_key
        try:
            return await call_gemini(
                message,
                api_key,
                history=history,
                model=model_name,
                mcp_client=mcp_client,
            )
        except _GeminiRetryableError as exc:
            last_exc = exc
            _MODEL_COOLDOWNS[(key_tag, model_name)] = time.monotonic() + exc.cooldown_s
            logger.warning(
                "Gemini transient/rate-limit on model=%s key=...%s (cooldown=%.0fs); trying next fallback (%d/%d): %s",
                model_name,
                key_tag,
                exc.cooldown_s,
                idx + 1,
                len(candidates),
                exc,
            )

    assert last_exc is not None
    raise last_exc


async def ask_llm(
    message: str,
    history: list[dict[str, str]] | None = None,
    use_rag: bool = True,
    mcp_client: DeviceMCPClient | None = None,
) -> str:
    """Route a text message (with optional history, RAG context, and device MCP tools) to Gemini or Groq."""
    gemini_keys = _get_gemini_api_keys()
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()

    llm_message = message
    if use_rag and RAG_ENABLED and await _should_use_rag(message, mcp_client):
        try:
            results = await rag_store.search(message, top_k=6)
            if results:
                context = rag_store.format_context(results)
                llm_message = (
                    f"Tài liệu tham khảo liên quan:\n{context}\n\n"
                    f"Câu hỏi của người dùng: {message}"
                )
        except Exception as exc:
            logger.warning("RAG lookup failed (continuing without RAG): %s", exc)

    if mcp_client is not None and mcp_client.stm32_degraded:
        recovery_detail = (
            f" ({mcp_client.last_recovery_message})"
            if mcp_client.last_recovery_message
            else ""
        )
        llm_message += (
            f"\n\n[Lưu ý trạng thái phần cứng: STM32 đang ở chế độ degraded/recovery{recovery_detail}. "
            "Hãy ưu tiên kiểm tra lỗi hoặc thông báo rõ cho người dùng nếu thao tác STM32 thất bại.]"
        )

    if (
        mcp_client is not None
        and mcp_client.has_unseen_proposal_result
        and mcp_client.last_proposal_result
    ):
        prop_json = json.dumps(mcp_client.last_proposal_result, ensure_ascii=False)
        llm_message += (
            f"\n\n[Cập nhật bất đồng bộ từ STM32 (0x93): {prop_json}. "
            "Hãy lưu ý kết quả xác nhận này khi trả lời người dùng.]"
        )
        mcp_client.has_unseen_proposal_result = False

    if provider == "groq" and groq_key:
        return await call_groq(llm_message, groq_key, history=history, mcp_client=mcp_client)
    if gemini_keys:
        return await _call_gemini_with_fallback(
            llm_message,
            gemini_keys,
            history=history,
            mcp_client=mcp_client,
        )
    if groq_key:
        return await call_groq(llm_message, groq_key, history=history, mcp_client=mcp_client)

    raise ValueError("Chưa cấu hình GEMINI_API_KEY hoặc GROQ_API_KEY trong file .env")


async def chat_with_memory(
    session_id: str,
    message: str,
    mcp_client: DeviceMCPClient | None = None,
) -> tuple[str, int]:
    """Chat with LLM using stored history for session_id. Returns (reply, history_length)."""
    history = memory.get_history(session_id)
    reply = await ask_llm(message, history=history, mcp_client=mcp_client)
    memory.append_turn(session_id, message, reply)
    return reply, len(memory.get_history(session_id))


def invalidate_static_docs_cache() -> None:
    """Clear cached static Markdown manuals so next LLM call reloads from disk."""
    global _STATIC_DOCS_CACHE
    _STATIC_DOCS_CACHE = None


def reset_model_cooldowns() -> int:
    """Clear all active Gemini model rate-limit/transient cooldown entries."""
    cleared = len(_MODEL_COOLDOWNS)
    _MODEL_COOLDOWNS.clear()
    return cleared


def set_runtime_doc_mode(
    rag_enabled: bool | None = None,
    full_context_docs: bool | None = None,
) -> None:
    """Toggle RAG vs Full-Context mode at runtime."""
    global RAG_ENABLED, FULL_CONTEXT_DOCS_ENABLED
    if rag_enabled is not None:
        RAG_ENABLED = bool(rag_enabled)
        os.environ["RAG_ENABLED"] = "true" if RAG_ENABLED else "false"
    if full_context_docs is not None:
        FULL_CONTEXT_DOCS_ENABLED = bool(full_context_docs)
        os.environ["FULL_CONTEXT_DOCS"] = "true" if FULL_CONTEXT_DOCS_ENABLED else "false"


def get_llm_runtime_status() -> dict[str, Any]:
    """Return safe runtime LLM configuration, fallback chain, and active cooldowns."""
    now = time.monotonic()
    active_cooldowns = [
        {
            "key_tag": f"...{key_tag}",
            "model": model_name,
            "remaining_s": max(1, int(expires_at - now)),
        }
        for (key_tag, model_name), expires_at in _MODEL_COOLDOWNS.items()
        if expires_at > now
    ]
    static_docs = _load_static_docs() if FULL_CONTEXT_DOCS_ENABLED else ""
    return {
        "provider": os.getenv("LLM_PROVIDER", "gemini").strip().lower(),
        "model_chain": _get_gemini_model_chain(),
        "api_key_count": len(_get_gemini_api_keys()),
        "groq_configured": bool(os.getenv("GROQ_API_KEY", "").strip()),
        "rag_enabled": RAG_ENABLED,
        "full_context_docs_enabled": FULL_CONTEXT_DOCS_ENABLED,
        "static_docs_chars": len(static_docs),
        "cooldowns": active_cooldowns,
    }


async def close_http_client() -> None:
    """Close shared LLM keep-alive AsyncClient during server shutdown."""
    global _llm_http_client
    if _llm_http_client is not None and not _llm_http_client.is_closed:
        await _llm_http_client.aclose()
    _llm_http_client = None
