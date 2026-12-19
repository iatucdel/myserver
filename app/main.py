import asyncio
from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
from typing import Any
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.dashboard_api import router as dashboard_router
from app.doc_converter import router as tools_router
from app.llm import chat_with_memory, close_http_client, memory
from app.ota import router as ota_router
from app.rag import close_embed_client, router as rag_router
from app.runtime import install_windows_loop_filter, session_registry
from app.stt import close_stt_http_client
from app.tts import close_tts_http_client, preload_piper
from app.ws_server import router as ws_router

WEB_DIR = Path(__file__).resolve().parent / "web"


class ChatRequest(BaseModel):
    message: str
    session_id: str = "default"


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    history_length: int


LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


def _configure_logging() -> None:
    """Ensure INFO logs for `app.*` emit under `uvicorn --reload` while silencing noisy HTTP logs."""
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    app_logger = logging.getLogger("app")
    app_logger.setLevel(logging.INFO)
    root = logging.getLogger()
    if not root.handlers and not app_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        app_logger.addHandler(handler)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize runtime hooks on startup and close HTTP connection pools cleanly on shutdown."""
    _configure_logging()
    install_windows_loop_filter(asyncio.get_running_loop())
    await preload_piper()
    session_registry.mark_server_started()
    session_registry.emit("system", "Webserver khởi động hoàn tất")
    try:
        yield
    finally:
        await close_http_client()
        await close_tts_http_client()
        await close_embed_client()
        await close_stt_http_client()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    _configure_logging()
    application = FastAPI(title="myserver", version="0.2.0", lifespan=lifespan)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    WEB_DIR.mkdir(parents=True, exist_ok=True)
    application.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    @application.get("/", include_in_schema=False)
    async def index_page() -> FileResponse:
        """Serve the embedded Industrial IoT Web Dashboard."""
        index_file = WEB_DIR / "index.html"
        if not index_file.exists():
            raise HTTPException(status_code=404, detail="Dashboard UI chưa được khởi tạo")
        return FileResponse(index_file)

    @application.get("/health", tags=["system"])
    async def healthcheck() -> JSONResponse:
        """Lightweight liveness/readiness healthcheck endpoint."""
        return JSONResponse(
            {
                "status": "ok",
                "uptime_s": session_registry.server_uptime_s(),
                "active_devices": session_registry.active_count(),
            }
        )

    @application.post("/chat", response_model=ChatResponse)
    async def chat(req: ChatRequest) -> ChatResponse:
        """Multi-turn text chat endpoint with per-session conversation memory."""
        try:
            reply, history_length = await chat_with_memory(req.session_id, req.message)
            return ChatResponse(
                session_id=req.session_id,
                reply=reply,
                history_length=history_length,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"LLM error: {e}")

    @application.delete("/chat/{session_id}")
    async def clear_chat(session_id: str) -> dict[str, Any]:
        """Clear stored conversation history for a session."""
        existed = memory.clear(session_id)
        return {"session_id": session_id, "cleared": existed}

    application.include_router(dashboard_router)
    application.include_router(ota_router)
    application.include_router(tools_router)
    application.include_router(rag_router)
    application.include_router(ws_router)
    return application


app = create_app()


def main() -> None:
    """Application entry point."""
    _configure_logging()
    host = os.getenv("SERVER_HOST", "0.0.0.0")
    port = int(os.getenv("SERVER_PORT", "8000"))
    uvicorn.run("app.main:app", host=host, port=port, reload=True)


if __name__ == "__main__":
    main()
