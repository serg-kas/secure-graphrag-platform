"""Request/response schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    roles: list[str]


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=4000)
    thread_id: str | None = None


class ChatResponse(BaseModel):
    answer: str
    citations: list[str]
    blocked: bool = False
    blocked_reason: str = ""
    output_blocked: bool = False
    output_blocked_reason: str = ""
