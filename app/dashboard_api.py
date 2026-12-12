import asyncio
import json
import os
from pathlib import Path
import time
from typing import Any, AsyncIterator
from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

import app.doc_converter as doc_converter
from app.llm import (
    chat_with_memory,
    get_llm_runtime_status,
    invalidate_static_docs_cache,
    memory,
    reset_model_cooldowns,
    set_runtime_doc_mode,
)
from app.mcp_client import MCPCallError
from app.ota import _detect_lan_ip, _resolve_ws_url
from app.rag import get_rag_runtime_status
from app.runtime import session_registry
from app.tts import get_tts_runtime_status, set_runtime_tts_config

router = APIRouter(prefix="/api", tags=["dashboard"])


class MCPToolCallRequest(BaseModel):
    tool_name: str = Field(..., min_length=1)
    arguments: dict[str, Any] = Field(default_factory=dict)


class DashboardChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    session_id: str = "web-console"
    device_session_id: str | None = None


class RuntimeSettingsPatch(BaseModel):
    tts_provider: str | None = None
    tts_gain: float | None = None
    piper_length_scale: float | None = None
    rag_enabled: bool | None = None
    full_context_docs_enabled: bool | None = None


def _count_docs_summary() -> dict[str, int]:
    files_count = (
        sum(1 for p in doc_converter.DATASHEET_FILES_DIR.iterdir() if p.is_file())
        if doc_converter.DATASHEET_FILES_DIR.exists()
        else 0
    )
    md_count = (
        sum(1 for p in doc_converter.DATASHEET_MD_DIR.glob("*.md") if p.is_file())
        if doc_converter.DATASHEET_MD_DIR.exists()
        else 0
    )
    return {"raw_files": files_count, "md_files": md_count}


@router.get("/overview")
async def get_overview(request: Request) -> dict[str, Any]:
    """Return overall server health, network endpoints, active devices, and subsystem statuses."""
    lan_ip = _detect_lan_ip()
    ws_url = _resolve_ws_url(request)
    scheme = request.url.scheme or "http"
    port = os.getenv("SERVER_PORT", "8000")
    host_header = request.headers.get("host", "").strip()
    if host_header and not host_header.startswith(("127.0.0.1", "localhost", "0.0.0.0", "testserver")):
        http_base = f"{scheme}://{host_header}"
    else:
        http_base = f"{scheme}://{lan_ip}:{port}"

    return {
        "uptime_s": session_registry.server_uptime_s(),
        "started_at": session_registry.server_started_iso,
        "lan_ip": lan_ip,
        "ws_url": ws_url,
        "ota_url": f"{http_base}/datalogger-host/ota/",
        "active_devices": session_registry.active_count(),
        "devices": session_registry.list_sessions(),
        "llm": get_llm_runtime_status(),
        "tts": get_tts_runtime_status(),
        "rag": get_rag_runtime_status(),
        "docs": _count_docs_summary(),
    }


@router.get("/devices")
async def list_devices() -> dict[str, Any]:
    """List currently connected ESP32 WebSocket sessions and their discovered MCP tools."""
    return {"devices": session_registry.list_sessions()}


@router.post("/devices/{session_id}/mcp/call")
async def call_device_mcp_tool(
    session_id: str,
    req: MCPToolCallRequest,
) -> dict[str, Any]:
    """Invoke an MCP tool directly on a connected ESP32 session from the web dashboard."""
    session = session_registry.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy ESP32 session: {session_id}")

    t0 = time.perf_counter()
    try:
        raw_result = await session.mcp_client.call_tool(req.tool_name, req.arguments)
    except MCPCallError as exc:
        session_registry.emit(
            "mcp",
            f"Dashboard gọi {req.tool_name} thất bại: {exc}",
            level="warning",
            session_id=session_id,
            device_id=session.device_id,
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    session.touch()
    parsed: Any = None
    try:
        parsed = json.loads(raw_result)
    except (json.JSONDecodeError, TypeError):
        pass

    session_registry.emit(
        "mcp",
        f"Dashboard -> {req.tool_name}({req.arguments}) [{elapsed_ms}ms]",
        session_id=session_id,
        device_id=session.device_id,
    )
    return {
        "ok": True,
        "session_id": session_id,
        "tool_name": req.tool_name,
        "elapsed_ms": elapsed_ms,
        "result": raw_result,
        "parsed": parsed,
    }


@router.get("/history")
async def list_chat_history() -> dict[str, Any]:
    """List all persisted conversation sessions."""
    return {"sessions": memory.list_sessions()}


@router.get("/history/{memory_key}")
async def get_chat_history(memory_key: str) -> dict[str, Any]:
    """Return full message list for a conversation memory key."""
    return {"session_id": memory_key, "messages": memory.get_history(memory_key)}


@router.delete("/history/{memory_key}")
async def delete_chat_history(memory_key: str) -> dict[str, Any]:
    """Delete persisted conversation history for a session key."""
    cleared = memory.clear(memory_key)
    return {"session_id": memory_key, "cleared": cleared}


@router.post("/chat")
async def dashboard_chat(req: DashboardChatRequest) -> dict[str, Any]:
    """Chat with the AI assistant from Web UI, optionally bound to a live ESP32 MCP session."""
    mcp_client = None
    if req.device_session_id:
        session = session_registry.get(req.device_session_id)
        if session is None:
            raise HTTPException(
                status_code=404,
                detail=f"ESP32 session không còn trực tuyến: {req.device_session_id}",
            )
        mcp_client = session.mcp_client

    try:
        reply, history_len = await chat_with_memory(
            req.session_id,
            req.message,
            mcp_client=mcp_client,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"LLM error: {exc}") from exc

    session_registry.emit(
        "chat",
        f"WebChat ({req.session_id}): {req.message[:80]}",
        session_id=req.device_session_id,
    )
    return {
        "session_id": req.session_id,
        "reply": reply,
        "history_length": history_len,
        "mcp_attached": mcp_client is not None,
    }


@router.get("/settings")
async def get_settings() -> dict[str, Any]:
    """Return runtime LLM, TTS, and RAG/doc settings."""
    return {
        "llm": get_llm_runtime_status(),
        "tts": get_tts_runtime_status(),
        "rag": get_rag_runtime_status(),
    }


@router.patch("/settings")
async def update_settings(patch: RuntimeSettingsPatch) -> dict[str, Any]:
    """Update runtime TTS and document-mode settings immediately without restarting server."""
    try:
        tts_status = set_runtime_tts_config(
            provider=patch.tts_provider,
            gain=patch.tts_gain,
            piper_length_scale=patch.piper_length_scale,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    set_runtime_doc_mode(
        rag_enabled=patch.rag_enabled,
        full_context_docs=patch.full_context_docs_enabled,
    )
    session_registry.emit("system", "Cập nhật cấu hình runtime từ Web Dashboard")
    return {
        "llm": get_llm_runtime_status(),
        "tts": tts_status,
        "rag": get_rag_runtime_status(),
    }


@router.post("/llm/reset-cooldowns")
async def api_reset_cooldowns() -> dict[str, Any]:
    """Clear active Gemini model cooldowns so all fallback models are retried immediately."""
    cleared = reset_model_cooldowns()
    session_registry.emit("system", f"Đã xóa {cleared} cooldown model LLM")
    return {"cleared": cleared, "llm": get_llm_runtime_status()}


@router.post("/docs/upload")
async def upload_datasheet_file(
    file: UploadFile = File(...),
    auto_convert: bool = Form(default=True),
    overwrite: bool = Form(default=True),
) -> dict[str, Any]:
    """Upload a .md file directly to datasheet/md_files or a raw document to datasheet/files."""
    filename = Path(file.filename or "").name
    if not filename:
        raise HTTPException(status_code=400, detail="Thiếu tên file upload.")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="File rỗng.")

    suffix = Path(filename).suffix.lower()
    if suffix in (".md", ".markdown"):
        safe_stem = doc_converter.sanitize_output_stem(filename)
        md_dir = doc_converter.DATASHEET_MD_DIR
        md_dir.mkdir(parents=True, exist_ok=True)
        dest = md_dir / f"{safe_stem}.md"
        if dest.exists() and not overwrite:
            raise HTTPException(status_code=409, detail=f"File {dest.name} đã tồn tại.")
        text = content.decode("utf-8", errors="replace")
        dest.write_text(text, encoding="utf-8")
        invalidate_static_docs_cache()
        session_registry.emit("docs", f"Đã tải lên tài liệu Markdown: {dest.name}")
        return {
            "status": "uploaded_md",
            "filename": dest.name,
            "chars": len(text),
            "converted": [{"md_path": str(dest), "chars": len(text)}],
        }

    files_dir = doc_converter.DATASHEET_FILES_DIR
    files_dir.mkdir(parents=True, exist_ok=True)
    raw_dest = files_dir / filename
    raw_dest.write_bytes(content)
    session_registry.emit("docs", f"Đã lưu file gốc: {filename} ({len(content)} bytes)")

    if auto_convert:
        try:
            conv = await doc_converter.convert_datasheet_directory(
                filename=filename,
                overwrite=overwrite,
            )
            invalidate_static_docs_cache()
            return {"status": "uploaded_and_converted", "filename": filename, **conv}
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Lỗi chuyển đổi tài liệu: {exc}") from exc

    return {"status": "uploaded_raw", "filename": filename, "bytes": len(content)}


@router.get("/events/recent")
async def get_recent_events(limit: int = Query(default=80, ge=1, le=250)) -> dict[str, Any]:
    """Return recent server events from the in-memory ring buffer."""
    return {"events": session_registry.recent_events(limit=limit)}


@router.get("/events")
async def stream_events() -> StreamingResponse:
    """Stream real-time server events as Server-Sent Events (SSE)."""

    async def _generator() -> AsyncIterator[str]:
        for ev in session_registry.recent_events(limit=30):
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

        sub = session_registry.subscribe()
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(sub.__anext__(), timeout=15.0)
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        except asyncio.CancelledError:
            await sub.aclose()
            raise

    return StreamingResponse(
        _generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
