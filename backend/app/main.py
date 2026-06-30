from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import get_settings
from app.core.database import (
    StoredConversation,
    get_store,
    message_to_response,
    new_message,
    utc_now_iso,
)
from app.models.schemas import (
    AgentStatusResponse,
    ConversationCreate,
    ConversationDetail,
    ConversationRename,
    ConversationSummary,
    MeResponse,
    SendMessageRequest,
)
from app.services.foundry import FoundryAgentService, StreamAccumulator


logger = logging.getLogger("enterprise_compliance_agent")
logger.setLevel(logging.INFO)
settings = get_settings()
store = get_store(settings)
foundry_service = FoundryAgentService(settings)
STATIC_DIR = Path(__file__).resolve().parents[2] / "static"
AGENT_STATUS_TTL_SECONDS = 30
agent_status_cache: tuple[datetime, AgentStatusResponse] | None = None
agent_status_lock = asyncio.Lock()


@asynccontextmanager
async def lifespan(_: FastAPI):
    await store.initialize()
    try:
        yield
    finally:
        await foundry_service.close()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if (STATIC_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception):
    logger.exception("Unhandled server exception", exc_info=exc)
    detail = "Internal Server Error"
    if settings.is_development:
        detail = f"{type(exc).__name__}: {exc}"
    return JSONResponse(status_code=500, content={"detail": detail})


@app.middleware("http")
async def log_api_requests(request: Request, call_next):
    try:
        response = await call_next(request)
        if request.url.path.startswith("/api/") and response.status_code >= 400:
            logger.warning("%s %s -> %s", request.method, request.url.path, response.status_code)
        return response
    except Exception:
        logger.exception("Unhandled error for %s %s", request.method, request.url.path)
        raise


def summarize(conversation: StoredConversation) -> ConversationSummary:
    preview = next(
        (message.content for message in reversed(conversation.messages) if message.content.strip()),
        None,
    )
    return ConversationSummary(
        id=conversation.id,
        title=conversation.title,
        created_at=datetime.fromisoformat(conversation.created_at),
        updated_at=datetime.fromisoformat(conversation.updated_at),
        last_message_preview=preview[:120] if preview else None,
    )


def detail(conversation: StoredConversation) -> ConversationDetail:
    summary = summarize(conversation)
    return ConversationDetail(
        **summary.model_dump(),
        foundry_conversation_id=conversation.foundry_conversation_id,
        messages=[message_to_response(message) for message in conversation.messages],
    )


async def require_conversation(conversation_id: str, user: AuthenticatedUser) -> StoredConversation:
    conversation = await store.get_conversation(conversation_id, user.oid)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conversation


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/me", response_model=MeResponse)
async def me(user: Annotated[AuthenticatedUser, Depends(get_current_user)]) -> MeResponse:
    return MeResponse(
        oid=user.oid,
        name=user.name,
        email=user.email,
        scopes=sorted(user.scopes),
    )


@app.get("/api/agent/status", response_model=AgentStatusResponse)
async def agent_status(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> AgentStatusResponse:
    global agent_status_cache

    if agent_status_cache:
        last_checked, cached = agent_status_cache
        if datetime.utcnow() - last_checked < timedelta(seconds=AGENT_STATUS_TTL_SECONDS):
            return cached

    async with agent_status_lock:
        if agent_status_cache:
            last_checked, cached = agent_status_cache
            if datetime.utcnow() - last_checked < timedelta(seconds=AGENT_STATUS_TTL_SECONDS):
                return cached

        try:
            conversation_id = await asyncio.wait_for(
                foundry_service.create_conversation(
                    title="status-check",
                    user_isolation_key=user.oid,
                ),
                timeout=15,
            )
            accumulator = StreamAccumulator()
            async for _ in foundry_service.stream_message(
                conversation_id=conversation_id,
                message="Reply with the single word ready.",
                user_isolation_key=user.oid,
                user_name=user.name,
                accumulator=accumulator,
            ):
                if accumulator.text_parts:
                    break
            fresh = AgentStatusResponse(
                agent_id=settings.ai_agent_id,
                project_endpoint=settings.ai_agent_endpoint,
                status="ready",
                message="Agent responded successfully to a live probe.",
            )
        except Exception as exc:
            fresh = AgentStatusResponse(
                agent_id=settings.ai_agent_id,
                project_endpoint=settings.ai_agent_endpoint,
                status="degraded",
                message=str(exc),
            )

        agent_status_cache = (datetime.utcnow(), fresh)
        return fresh


@app.get("/api/conversations", response_model=list[ConversationSummary])
async def list_conversations(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> list[ConversationSummary]:
    conversations = await store.list_conversations(user.oid)
    return [summarize(conversation) for conversation in conversations]


@app.post("/api/conversations", response_model=ConversationDetail, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: ConversationCreate,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ConversationDetail:
    title = (body.title or "New conversation").strip() or "New conversation"
    try:
        # Create local conversation immediately; Foundry conversation is lazily created on first message.
        foundry_conversation_id = f"local-{uuid4()}"
        conversation = await store.create_conversation(
            user_oid=user.oid,
            title=title[:160],
            foundry_conversation_id=foundry_conversation_id,
        )
        return detail(conversation)
    except Exception as exc:
        logger.exception("Failed to create conversation for user %s", user.oid)
        raise HTTPException(status_code=502, detail=f"Conversation creation failed: {exc}") from exc


@app.get("/api/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: str,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ConversationDetail:
    conversation = await require_conversation(conversation_id, user)
    return detail(conversation)


@app.patch("/api/conversations/{conversation_id}", response_model=ConversationDetail)
async def rename_conversation(
    conversation_id: str,
    body: ConversationRename,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> ConversationDetail:
    conversation = await require_conversation(conversation_id, user)
    conversation.title = body.title.strip()[:160]
    conversation.updated_at = utc_now_iso()
    saved = await store.save_conversation(conversation)
    return detail(saved)


@app.delete("/api/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: str,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> Response:
    deleted = await store.delete_conversation(conversation_id, user.oid)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.delete("/api/conversations", status_code=status.HTTP_204_NO_CONTENT)
async def delete_all_conversations(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
) -> Response:
    await store.delete_all_conversations(user.oid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/api/conversations/{conversation_id}/messages/stream")
async def stream_message(
    conversation_id: str,
    body: SendMessageRequest,
    request: Request,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
):
    try:
        conversation = await require_conversation(conversation_id, user)
    except Exception:
        logger.exception("Failed to resolve conversation %s for user %s", conversation_id, user.oid)
        raise

    content = body.content.strip()
    if not content:
        raise HTTPException(status_code=400, detail="Message content is required.")

    if conversation.title == "New conversation":
        conversation.title = content[:80]
    conversation.updated_at = utc_now_iso()
    conversation.messages.append(new_message(role="user", content=content))
    try:
        if conversation.foundry_conversation_id.startswith("local-"):
            conversation.foundry_conversation_id = await foundry_service.create_conversation(
                title=conversation.title,
                user_isolation_key=user.oid,
            )

        await store.save_conversation(conversation)
    except Exception as exc:
        logger.exception("Failed to persist user message for conversation %s", conversation_id)
        raise HTTPException(status_code=500, detail=f"Failed to save message: {exc}") from exc

    async def event_stream():
        accumulator = StreamAccumulator()
        try:
            yield 'data: {"type":"message_start"}\n\n'
            async for event in foundry_service.stream_message(
                conversation_id=conversation.foundry_conversation_id,
                message=content,
                user_isolation_key=user.oid,
                user_name=user.name,
                accumulator=accumulator,
            ):
                if await request.is_disconnected():
                    conversation.messages.append(
                        new_message(
                            role="assistant",
                            content=accumulator.text or "Request cancelled.",
                            status="cancelled",
                            annotations=accumulator.annotations,
                            usage=accumulator.usage,
                        )
                    )
                    conversation.updated_at = utc_now_iso()
                    await store.save_conversation(conversation)
                    yield 'data: {"type":"done"}\n\n'
                    return
                yield f"data: {json.dumps(event)}\n\n"

            conversation.messages.append(
                new_message(
                    role="assistant",
                    content=accumulator.text,
                    status="completed",
                    annotations=accumulator.annotations,
                    usage=accumulator.usage,
                )
            )
            conversation.updated_at = utc_now_iso()
            await store.save_conversation(conversation)
            yield 'data: {"type":"done"}\n\n'
        except Exception as exc:
            conversation.messages.append(
                new_message(
                    role="assistant",
                    content=accumulator.text,
                    status="failed",
                    annotations=accumulator.annotations,
                    usage=accumulator.usage,
                )
            )
            conversation.updated_at = utc_now_iso()
            await store.save_conversation(conversation)
            payload = {"type": "error", "message": str(exc)}
            yield f"data: {json.dumps(payload)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/{full_path:path}")
async def serve_frontend(full_path: str):
    index_file = STATIC_DIR / "index.html"
    if full_path:
        candidate = (STATIC_DIR / full_path).resolve()
        static_root = STATIC_DIR.resolve()
        if candidate.is_file() and candidate.is_relative_to(static_root):
            return FileResponse(candidate)
    if index_file.exists():
        return FileResponse(index_file)
    return JSONResponse(
        status_code=404,
        content={"detail": "Frontend build not found. Run the frontend build first."},
    )
