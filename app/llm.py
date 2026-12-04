from datetime import datetime
import json
import logging
import os
from pathlib import Path
import threading
import httpx
from dotenv import load_dotenv

from app.rag import rag_store

load_dotenv()

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "Bạn là trợ lý AI của hệ thống Datalogger công nghiệp STM32 + ESP32-S3. "
    "Khi có 'Tài liệu tham khảo liên quan', hãy ưu tiên bám sát thông số, sơ đồ chân, "
    "quy trình và mã lỗi trong tài liệu đó; không tự bịa thông số ngoài tài liệu. "
    "Hãy trả lời ngắn gọn, rõ ràng bằng tiếng Việt."
)

RAG_ENABLED = os.getenv("RAG_ENABLED", "true").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)

MAX_HISTORY_MESSAGES = 20  # Keep last 10 turns (10 user + 10 assistant messages)
HISTORY_FILE = Path(__file__).resolve().parents[1] / "data" / "conversation_history.json"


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


memory = ConversationMemory()


async def call_gemini(
    message: str,
    api_key: str,
    history: list[dict[str, str]] | None = None,
    model: str | None = None,
) -> str:
    """Call Google Gemini generateContent REST API with optional conversation history."""
    model_name = model or os.getenv("GEMINI_MODEL", "gemini-3-flash-preview")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"

    contents = []
    for msg in history or []:
        # Gemini uses "model" instead of "assistant"
        role = "model" if msg["role"] == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": msg["content"]}]})
    contents.append({"role": "user", "parts": [{"text": message}]})

    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, params={"key": api_key}, json=payload)
        resp.raise_for_status()
        candidates = resp.json().get("candidates", [])
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts).strip()


async def call_groq(
    message: str,
    api_key: str,
    history: list[dict[str, str]] | None = None,
    model: str | None = None,
) -> str:
    """Call Groq OpenAI-compatible chat completions API with optional conversation history."""
    model_name = model or os.getenv("GROQ_LLM_MODEL", "llama-3.3-70b-versatile")
    headers = {"Authorization": f"Bearer {api_key}"}

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for msg in history or []:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": message})

    payload = {"model": model_name, "messages": messages}
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
            json=payload,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"].strip()


async def ask_llm(
    message: str,
    history: list[dict[str, str]] | None = None,
    use_rag: bool = True,
) -> str:
    """Route a text message (with optional history and RAG context) to Gemini or Groq."""
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()

    llm_message = message
    if use_rag and RAG_ENABLED:
        try:
            results = await rag_store.search(message, top_k=4)
            if results:
                context = rag_store.format_context(results)
                llm_message = (
                    f"Tài liệu tham khảo liên quan:\n{context}\n\n"
                    f"Câu hỏi của người dùng: {message}"
                )
        except Exception as exc:
            logger.warning("RAG lookup failed (continuing without RAG): %s", exc)

    if provider == "groq" and groq_key:
        return await call_groq(llm_message, groq_key, history=history)
    if gemini_key:
        return await call_gemini(llm_message, gemini_key, history=history)
    if groq_key:
        return await call_groq(llm_message, groq_key, history=history)

    raise ValueError("Chưa cấu hình GEMINI_API_KEY hoặc GROQ_API_KEY trong file .env")


async def chat_with_memory(session_id: str, message: str) -> tuple[str, int]:
    """Chat with LLM using stored history for session_id. Returns (reply, history_length)."""
    history = memory.get_history(session_id)
    reply = await ask_llm(message, history=history)
    memory.append_turn(session_id, message, reply)
    return reply, len(memory.get_history(session_id))
