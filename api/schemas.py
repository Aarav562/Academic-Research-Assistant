"""Response bodies shared by several routes."""
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PaperRef(_Out):
    id: uuid.UUID
    filename: str
    title: Optional[str]
    authors: Optional[str]
    year: Optional[int]


class PaperOut(PaperRef):
    status: str
    error: Optional[str]
    page_count: Optional[int]
    doi: Optional[str]
    arxiv_id: Optional[str]
    size_bytes: int
    created_at: datetime


class CitationOut(_Out):
    id: uuid.UUID
    marker: int
    paper: PaperRef
    page: int
    section: str
    excerpt: str


class MessageOut(_Out):
    id: uuid.UUID
    role: str
    content: str
    status: str
    error: Optional[str]
    evidence: Optional[str]
    activities: List[str]
    web_sources: List[Any]
    checks: Optional[Dict[str, Any]] = None
    trace: Optional[Dict[str, Any]] = None
    citations: List[CitationOut]
    created_at: datetime


class ChatRef(_Out):
    id: uuid.UUID
    title: str


class ChatSummary(ChatRef):
    updated_at: datetime


class ChatOut(ChatSummary):
    all_papers: bool
    paper_ids: List[uuid.UUID]
    messages: List[MessageOut]


class MessageRef(_Out):
    id: uuid.UUID
    content: str


class NoteOut(_Out):
    id: uuid.UUID
    title: str
    body: str
    session: Optional[ChatRef]
    message: Optional[MessageRef]
    citations: List[CitationOut]
    created_at: datetime
    updated_at: datetime


class LinkOut(_Out):
    id: uuid.UUID
    source_id: uuid.UUID
    target_id: uuid.UUID
    kind: str
    reason: str
    status: str
    origin: str
    similarity: Optional[float]
    created_at: datetime


class ExplorationOut(_Out):
    id: uuid.UUID
    status: str
    error: Optional[str]
    notes: List[Any]
    approaches: List[Any]
    citations: List[CitationOut]
    created_at: datetime
