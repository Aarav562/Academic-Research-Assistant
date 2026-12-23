"""Database tables.

Every table a user can reach carries ``owner_id``. Rows that point at a paper or a note do so
through (id, owner_id), so Postgres itself refuses a reference to another user's data.
"""
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey, ForeignKeyConstraint,
                        Identity, Index, Integer, String, UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, REAL, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.db import Base, Text

PAPER_STATUSES = ("queued", "processing", "ready", "failed")
MESSAGE_STATUSES = ("pending", "complete", "failed")
# What an answer rests on:
#   cited         at least one passage from the user's papers is cited
#   uncited       passages were found, but the answer does not cite any of them
#   insufficient  the papers do not answer the question
#   web, calculation, general   answered without the papers
EVIDENCE = ("cited", "uncited", "insufficient", "web", "calculation", "general")
LINK_KINDS = ("same_dataset", "compares_methods", "addresses_limitation", "supports", "contradicts")
LINK_STATUSES = ("suggested", "accepted", "dismissed")  # suggested: from before notes were linked automatically


def _one_of(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _owner() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=_now, server_default=func.now())


def _updated() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=_now, onupdate=_now, server_default=func.now())


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = _id()
    email: Mapped[str] = mapped_column(String(320), unique=True)  # stored lower-case
    password_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Paper(Base):
    __tablename__ = "papers"
    __table_args__ = (
        UniqueConstraint("owner_id", "sha256"),  # the same file is one paper, however often it is uploaded
        UniqueConstraint("id", "owner_id"),
        CheckConstraint(_one_of("status", PAPER_STATUSES), name="papers_status_check"),
        Index("ix_papers_queue", "created_at", postgresql_where=text("status = 'queued'")),
    )

    id: Mapped[uuid.UUID] = _id()
    owner_id: Mapped[uuid.UUID] = _owner()
    filename: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    error: Mapped[Optional[str]] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    index_key: Mapped[Optional[str]] = mapped_column(String(20))  # ingestion settings it was indexed with
    page_count: Mapped[Optional[int]] = mapped_column(Integer)
    title: Mapped[Optional[str]] = mapped_column(Text)
    authors: Mapped[Optional[str]] = mapped_column(Text)
    year: Mapped[Optional[int]] = mapped_column(Integer)
    doi: Mapped[Optional[str]] = mapped_column(Text)
    arxiv_id: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    indexed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class ChatSession(Base):
    __tablename__ = "chat_sessions"
    __table_args__ = (UniqueConstraint("id", "owner_id"),)

    id: Mapped[uuid.UUID] = _id()
    owner_id: Mapped[uuid.UUID] = _owner()
    title: Mapped[str] = mapped_column(Text, default="New chat")
    all_papers: Mapped[bool] = mapped_column(Boolean, default=True)  # False: only the papers linked below
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()

    papers: Mapped[List["ChatSessionPaper"]] = relationship(cascade="all, delete-orphan")
    messages: Mapped[List["Message"]] = relationship(order_by="Message.seq", passive_deletes=True)


class ChatSessionPaper(Base):
    __tablename__ = "chat_session_papers"
    __table_args__ = (
        ForeignKeyConstraint(["session_id", "owner_id"], ["chat_sessions.id", "chat_sessions.owner_id"],
                             ondelete="CASCADE"),
        ForeignKeyConstraint(["paper_id", "owner_id"], ["papers.id", "papers.owner_id"], ondelete="CASCADE"),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    paper_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, index=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("id", "owner_id"),
        ForeignKeyConstraint(["session_id", "owner_id"], ["chat_sessions.id", "chat_sessions.owner_id"],
                             ondelete="CASCADE"),
        CheckConstraint(_one_of("role", ("user", "assistant")), name="messages_role_check"),
        CheckConstraint(_one_of("status", MESSAGE_STATUSES), name="messages_status_check"),
        CheckConstraint(_one_of("evidence", EVIDENCE), name="messages_evidence_check"),
        # One answer at a time per chat, even if two tabs send a question at once.
        Index("uq_messages_one_pending", "session_id", unique=True, postgresql_where=text("status = 'pending'")),
        Index("ix_messages_session", "session_id", "seq"),
    )

    id: Mapped[uuid.UUID] = _id()
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    owner_id: Mapped[uuid.UUID] = _owner()
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="complete")
    error: Mapped[Optional[str]] = mapped_column(Text)
    evidence: Mapped[Optional[str]] = mapped_column(String(20))
    activities: Mapped[List[str]] = mapped_column(JSONB, default=list, server_default=text("'[]'"))
    web_sources: Mapped[List[Any]] = mapped_column(JSONB, default=list, server_default=text("'[]'"))
    # What checking the citations found (agents/verify.py): status, claims, unsupported, rewritten. None if not checked.
    checks: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB)
    # What answering took (utils/trace.py): seconds, steps, model calls with tokens, searches.
    trace: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created()

    citations: Mapped[List["Citation"]] = relationship(order_by="Citation.marker", passive_deletes=True)


class Note(Base):
    __tablename__ = "notes"
    __table_args__ = (
        UniqueConstraint("id", "owner_id"),
        UniqueConstraint("owner_id", "legacy_id"),  # importing the same file twice adds nothing
    )

    id: Mapped[uuid.UUID] = _id()
    owner_id: Mapped[uuid.UUID] = _owner()
    title: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    # Where the note was written. Deleting the chat keeps the note.
    session_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("chat_sessions.id", ondelete="SET NULL"), index=True)
    message_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("messages.id", ondelete="SET NULL"), index=True)
    legacy_id: Mapped[Optional[str]] = mapped_column(Text)
    # For finding similar notes. The key says which text and model the vector was made from.
    embedding: Mapped[Optional[List[float]]] = mapped_column(ARRAY(REAL), deferred=True)
    embedding_key: Mapped[Optional[str]] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()

    session: Mapped[Optional[ChatSession]] = relationship()
    message: Mapped[Optional[Message]] = relationship()
    citations: Mapped[List["Citation"]] = relationship(
        order_by="Citation.marker", cascade="all, delete-orphan", passive_deletes=True)


class Exploration(Base):
    """One request for research approaches, and what came back."""

    __tablename__ = "explorations"
    __table_args__ = (
        CheckConstraint(_one_of("status", MESSAGE_STATUSES), name="explorations_status_check"),
        Index("uq_explorations_one_pending", "owner_id", unique=True, postgresql_where=text("status = 'pending'")),
    )

    id: Mapped[uuid.UUID] = _id()
    owner_id: Mapped[uuid.UUID] = _owner()
    status: Mapped[str] = mapped_column(String(10), default="pending")
    error: Mapped[Optional[str]] = mapped_column(Text)
    # The notes as they were called then: [{id, name, selected}]. Unselected ones came in through a link.
    notes: Mapped[List[Any]] = mapped_column(JSONB, default=list, server_default=text("'[]'"))
    # [{question, why, test, facts: [{text, marker}]}]. No marker: no passage in the papers states this.
    approaches: Mapped[List[Any]] = mapped_column(JSONB, default=list, server_default=text("'[]'"))
    created_at: Mapped[datetime] = _created()

    citations: Mapped[List["Citation"]] = relationship(order_by="Citation.marker", passive_deletes=True)


class Citation(Base):
    """A passage that was really retrieved, attached to one answer, one note or one exploration.

    Notes get their own copy, so deleting the chat does not take the evidence away.
    """

    __tablename__ = "citations"
    __table_args__ = (
        ForeignKeyConstraint(["paper_id", "owner_id"], ["papers.id", "papers.owner_id"], ondelete="CASCADE"),
        CheckConstraint("num_nonnulls(message_id, note_id, exploration_id) = 1", name="citations_one_parent_check"),
    )

    id: Mapped[uuid.UUID] = _id()
    owner_id: Mapped[uuid.UUID] = _owner()
    paper_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    message_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    note_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("notes.id", ondelete="CASCADE"), index=True)
    exploration_id: Mapped[Optional[uuid.UUID]] = mapped_column(ForeignKey("explorations.id", ondelete="CASCADE"), index=True)
    marker: Mapped[int] = mapped_column(Integer)  # the n in [n]
    chunk_id: Mapped[str] = mapped_column(Text)
    page: Mapped[int] = mapped_column(Integer)
    section: Mapped[str] = mapped_column(Text, default="")
    excerpt: Mapped[str] = mapped_column(Text)

    paper: Mapped[Paper] = relationship(foreign_keys=[paper_id],
                                        primaryjoin="Citation.paper_id == Paper.id", viewonly=True)


class NoteLink(Base):
    __tablename__ = "note_links"
    __table_args__ = (
        ForeignKeyConstraint(["source_id", "owner_id"], ["notes.id", "notes.owner_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["target_id", "owner_id"], ["notes.id", "notes.owner_id"], ondelete="CASCADE"),
        CheckConstraint("source_id <> target_id", name="note_links_distinct_check"),
        CheckConstraint(_one_of("kind", LINK_KINDS), name="note_links_kind_check"),
        CheckConstraint(_one_of("status", LINK_STATUSES), name="note_links_status_check"),
        CheckConstraint(_one_of("origin", ("manual", "ai")), name="note_links_origin_check"),
        # One link of each kind per pair, in either direction.
        Index("uq_note_links_pair", text("least(source_id, target_id)"), text("greatest(source_id, target_id)"),
              "kind", unique=True),
    )

    id: Mapped[uuid.UUID] = _id()
    owner_id: Mapped[uuid.UUID] = _owner()
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="accepted")
    origin: Mapped[str] = mapped_column(String(10), default="manual")
    similarity: Mapped[Optional[float]] = mapped_column(Float)  # of the two notes, for links the model made
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class NoteComparison(Base):
    """Two notes the model has already compared, so that it moves on to other pairs next time."""

    __tablename__ = "note_comparisons"
    __table_args__ = (
        ForeignKeyConstraint(["first_id", "owner_id"], ["notes.id", "notes.owner_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["second_id", "owner_id"], ["notes.id", "notes.owner_id"], ondelete="CASCADE"),
        CheckConstraint("first_id < second_id", name="note_comparisons_order_check"),
    )

    first_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    second_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, index=True)
    owner_id: Mapped[uuid.UUID] = _owner()
    text_key: Mapped[str] = mapped_column(String(64))  # of both texts: an edited note is compared again
