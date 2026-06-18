"""Pydantic schemas shared across the backend.

Two layers:
- Internal dataclasses (ExtractedPage, Chunk, RetrievedChunk, ToolResult, JobStatus, ...)
- API request/response models used by FastAPI routers
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Internal data models
# ---------------------------------------------------------------------------

class ExtractedPage(BaseModel):
    """Output of an extractor; one logical page/section of a document."""
    text: str
    page_number: int = 1
    section: str = ""
    source_file: str
    doc_type: str
    project: str = "default"
    extra_metadata: dict[str, Any] = Field(default_factory=dict)


class Chunk(BaseModel):
    """Output of the chunker; one retrieval unit + its parent passage."""
    text: str
    parent_text: str = ""
    content_hash: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class RetrievedChunk(BaseModel):
    """One retrieved result returned by the retriever / MCP tools."""
    text: str
    parent_text: str = ""
    file_name: str
    doc_type: str
    page_number: int
    section: str
    project: str = "default"
    relevance_score: float = 0.0
    source_score: str = "vector"  # vector | bm25 | both


class ToolResult(BaseModel):
    """One row returned by an MCP search tool."""
    text: str
    parent_text: str = ""
    file_name: str
    section: str
    page_number: int
    excerpt: str
    relevance_score: float = 0.0


# ---------------------------------------------------------------------------
# Job / ingestion status
# ---------------------------------------------------------------------------

JobType = Literal["ingest_folder", "ingest_file", "upload", "sync", "delete"]
JobState = Literal["pending", "running", "done", "failed", "cancelled"]


class JobStatus(BaseModel):
    id: str
    type: JobType
    status: JobState
    progress: int = 0
    total: int = 0
    errors: list[str] = Field(default_factory=list)
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    result: dict[str, Any] = Field(default_factory=dict)


class IngestionReport(BaseModel):
    files_processed: int = 0
    chunks_created: int = 0
    files_skipped: int = 0
    files_deleted: int = 0
    errors: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# API request / response models
# ---------------------------------------------------------------------------

class ChatRequest(BaseModel):
    message: str
    conversation_id: Optional[str] = None
    project: Optional[str] = None


class Citation(BaseModel):
    file_name: str
    section: str
    page_number: int
    excerpt: str
    verified: bool = True


class ChatResult(BaseModel):
    answer: str
    evidence: list[Citation] = Field(default_factory=list)
    engineering_notes: str = ""
    verified: bool = True
    conversation_id: str
    tool_calls: list[str] = Field(default_factory=list)


class IngestRequest(BaseModel):
    doc_type: str
    folder_path: Optional[str] = None
    project: Optional[str] = None


class JobResponse(BaseModel):
    job_id: str


class SyncRequest(BaseModel):
    project: Optional[str] = None


class DocumentInfo(BaseModel):
    file_name: str
    doc_type: str
    chunk_count: int
    last_indexed: Optional[datetime] = None
    project: str = "default"


class DocumentsListResponse(BaseModel):
    collections: dict[str, list[DocumentInfo]] = Field(default_factory=dict)


class ConversationSummary(BaseModel):
    id: str
    title: str
    project: str
    created_at: datetime
    updated_at: datetime


class ConversationMessage(BaseModel):
    id: str
    role: Literal["user", "assistant", "system"]
    content: str
    sources: list[Citation] = Field(default_factory=list)
    created_at: datetime


class ConversationDetail(BaseModel):
    id: str
    title: str
    project: str
    created_at: datetime
    updated_at: datetime
    messages: list[ConversationMessage]


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded", "down"]
    chromadb: bool
    llm_provider: str
    llm_model: str
    llm_key_configured: bool
    embedding_provider: str
    embedding_model: str
    collections: dict[str, int] = Field(default_factory=dict)
    version: str = "0.1.0"
    project: str = "default"
