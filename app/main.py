import logging
import os
import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from app.doc_converter import router as tools_router
from app.llm import chat_with_memory, memory
from app.ota import router as ota_router
from app.rag import router as rag_router
from app.ws_server import router as ws_router


class ChatRequest(BaseModel):
    message: str
    session_id: str = "default"


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    history_length: int


LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


def _ensure_app_logging() -> None:
    """Ensure INFO logs for `app.*` modules emit even under `uvicorn --reload`."""
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    app_logger = logging.getLogger("app")
    app_logger.setLevel(logging.INFO)
    root = logging.getLogger()
    if not root.handlers and not app_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        app_logger.addHandler(handler)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    _ensure_app_logging()
    application = FastAPI(title="myserver", version="0.1.0")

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
    async def clear_chat(session_id: str) -> dict[str, object]:
        """Clear stored conversation history for a session."""
        existed = memory.clear(session_id)
        return {"session_id": session_id, "cleared": existed}

    application.include_router(ota_router)
    application.include_router(tools_router)
    application.include_router(rag_router)
    application.include_router(ws_router)
    return application


app = create_app()


def main() -> None:
    """Application entry point."""
    _ensure_app_logging()
    host = os.getenv("SERVER_HOST", "0.0.0.0")
    port = int(os.getenv("SERVER_PORT", "8000"))
    uvicorn.run("app.main:app", host=host, port=port, reload=True)


if __name__ == "__main__":
    main()
