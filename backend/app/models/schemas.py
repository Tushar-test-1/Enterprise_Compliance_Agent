from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class MeResponse(BaseModel):
    oid: str
    name: str
    email: str | None = None
    scopes: list[str]


class AgentStatusResponse(BaseModel):
    agent_id: str
    project_endpoint: str
    status: Literal["ready", "degraded"]
    message: str


class ConversationCreate(BaseModel):
    title: str | None = None


class ConversationRename(BaseModel):
    title: str = Field(min_length=1, max_length=160)


class UsageInfo(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


class Annotation(BaseModel):
    type: str
    label: str
    url: str | None = None
    file_id: str | None = None
    quote: str | None = None


class MessageResponse(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    content: str
    status: str
    annotations: list[Annotation] = Field(default_factory=list)
    usage: UsageInfo | None = None
    created_at: datetime


class ConversationSummary(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    last_message_preview: str | None = None


class ConversationDetail(ConversationSummary):
    foundry_conversation_id: str
    messages: list[MessageResponse]


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=12000)


class StreamEnvelope(BaseModel):
    type: str
    payload: dict[str, Any]
