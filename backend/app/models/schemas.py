"""Pydantic schemas for Robin 3.0 FastAPI backend."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class Citation(BaseModel):
    type: Literal["book", "repo", "web", "news", "memory", "attachment"]
    title: str
    source: str
    pages: list[int] = Field(default_factory=list)
    url: str | None = None
    snippet: str = ""
    book_id: str | None = None
    repo_id: str | None = None
    content_hash: str | None = None
    highlights: list[dict[str, float]] = Field(default_factory=list)


class PipelineStep(BaseModel):
    node: str
    label: str
    status: Literal["running", "done", "error"] = "done"


class AttachmentMeta(BaseModel):
    name: str
    kind: Literal["file", "folder"]
    file_count: int = 1
    chars: int = 0
    truncated: bool = False
    skipped_files: list[str] = Field(default_factory=list)


class MessageOut(BaseModel):
    id: str
    thread_id: str
    role: Literal["user", "assistant", "system"]
    content: str
    citations: list[Citation] = Field(default_factory=list)
    pipeline_steps: list[PipelineStep] = Field(default_factory=list)
    attachments: list[AttachmentMeta] = Field(default_factory=list)
    stopped: bool = False
    created_at: str


class ThreadCreate(BaseModel):
    title: str = "New Chat"
    model_choice: Literal["1", "2"] = "2"


class ThreadUpdate(BaseModel):
    title: str | None = None
    model_choice: Literal["1", "2"] | None = None


class ThreadSummary(BaseModel):
    id: str
    title: str
    model_choice: str
    created_at: str
    updated_at: str
    message_count: int = 0


class ThreadDetail(ThreadSummary):
    messages: list[MessageOut] = Field(default_factory=list)


class ChatRequest(BaseModel):
    thread_id: str
    message: str = Field(..., min_length=1, max_length=100_000)
    model_choice: Literal["1", "2"] = "2"
    provider_id: str | None = None
    model_id: str | None = None
    agent_mode: Literal[
        "auto",
        "oracle",
        "repo_search",
        "book_search",
        "personal_search",
        "specialist",
        "chat",
        "developer",
    ] = "auto"
    source_only: bool = False
    temporary: bool = False
    book_id: str | None = None
    repo_id: str | None = None
    repo_mode: Literal["analyze", "code"] = "analyze"
    file_context: str = Field(default="", max_length=100_000)
    folder_context: str = Field(default="", max_length=100_000)
    attachments: list[AttachmentMeta] = Field(default_factory=list, max_length=100)


class ConfirmationDecision(BaseModel):
    confirmation_id: str
    approved: bool


class RepoIngestRequest(BaseModel):
    repo_url: str = Field(..., min_length=1)


class MemoryCreate(BaseModel):
    content: str = Field(..., min_length=1)
    source: str = "manual"


class ToolExecuteRequest(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    confirmed: bool = False


class SettingsUpdate(BaseModel):
    user_name: str | None = None
    user_college: str | None = None
    user_grad_year: str | None = None
    user_interests: str | None = None
    user_vision: str | None = None
    user_stack: str | None = None
    robin_name: str | None = None
    robin_role: str | None = None
    robin_personality: str | None = None
    robin_mentor_areas: str | None = None
    qdrant_url: str | None = None
    ollama_base_url: str | None = None
    router_model: str | None = None
    rewrite_model: str | None = None
    local_oracle_model: str | None = None
    gemini_model: str | None = None
    embed_model: str | None = None
    memory_llm_model: str | None = None
    disable_memory_saves: bool | None = None
    gemini_keys: list[str] | None = None
    news_api_key: str | None = None
