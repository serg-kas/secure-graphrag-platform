"""FastAPI Gateway: /auth/login, /chat (SSE), /healthz."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from api.auth import User, authenticate, current_user, issue_token
from api.schemas import ChatRequest, ChatResponse, LoginRequest, LoginResponse
from orchestrator.graph import build_graph
from orchestrator.state import make_config, make_initial_state
from shared.config import get_settings
from shared.logging import get_logger, setup_logging
from shared.otel import setup_tracing

setup_logging()
setup_tracing("sgrag-api")
_log = get_logger(__name__)
settings = get_settings()

if not settings.jwt_secret:
    raise RuntimeError(
        "JWT_SECRET is not set. Generate one: `openssl rand -hex 32`, "
        "then `export JWT_SECRET=...` (or add to .env)."
    )


app = FastAPI(title="secure-graphrag-platform API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8501", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_graph = build_graph()  # compile once


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/auth/login", response_model=LoginResponse)
def login(req: LoginRequest) -> LoginResponse:
    user = authenticate(req.username, req.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )
    token = issue_token(user)
    _log.info("login: user=%s roles=%s", user.username, user.roles)
    return LoginResponse(access_token=token, roles=user.roles)


# @app.post("/chat", response_model=ChatResponse)
# def chat(req: ChatRequest, user: User = Depends(current_user)) -> ChatResponse:
@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, user: Annotated[User, Depends(current_user)], ) -> ChatResponse:
    """Synchronous chat: runs full agent and returns final answer."""
    _log.info("chat: user=%s roles=%s query=%r", user.username, user.roles, req.query[:80])
    state = make_initial_state(query=req.query, roles=user.roles, user_id=user.user_id)
    config = make_config(user.roles, thread_id=req.thread_id)
    final = _graph.invoke(state, config=config)
    return ChatResponse(
        answer=final.get("answer", ""),
        citations=final.get("used_chunk_ids", []) + final.get("used_node_ids", []),
        blocked=bool(final.get("blocked", False)),
        blocked_reason=final.get("blocked_reason", ""),
        output_blocked=bool(final.get("output_blocked", False)),
        output_blocked_reason=final.get("output_blocked_reason", ""),
    )


async def _sse_events(req: ChatRequest, user: User) -> AsyncIterator[str]:
    """SSE stream: send final answer in chunks after agent completes.

    MVP: real token streaming requires vLLM stream=True — TODO when vLLM is up.
    Here we stream the computed answer chunk-by-chunk for demo purposes.
    """
    state = make_initial_state(query=req.query, roles=user.roles, user_id=user.user_id)
    config = make_config(user.roles, thread_id=req.thread_id)
    final = await asyncio.to_thread(_graph.invoke, state, config)

    answer = final.get("answer", "")
    yield f"event: meta\ndata: {json.dumps({'citations': final.get('used_chunk_ids', []), 'blocked': final.get('blocked', False)})}\n\n"

    # Stream answer in chunks of ~40 chars
    for i in range(0, len(answer), 40):
        chunk = answer[i : i + 40]
        yield f"event: token\ndata: {json.dumps({'text': chunk})}\n\n"
        await asyncio.sleep(0.01)

    yield "event: done\ndata: {}\n\n"


@app.post("/chat/stream")
# async def chat_stream(
#     req: ChatRequest, user: User = Depends(current_user)
# ) -> StreamingResponse:
@app.post("/chat/stream")
async def chat_stream(
        req: ChatRequest,
        user: Annotated[User, Depends(current_user)],
) -> StreamingResponse:
    _log.info("chat_stream: user=%s roles=%s", user.username, user.roles)
    return StreamingResponse(
        _sse_events(req, user),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
