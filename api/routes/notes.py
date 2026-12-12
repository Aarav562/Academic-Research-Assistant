import uuid
from datetime import datetime, timezone
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from api.auth import current_user
from api.db import get_db
from api.models import ChatSession, Citation, Message, Note, User
from api.routes.common import owned
from api.schemas import NoteOut

router = APIRouter(prefix="/api/notes", tags=["notes"])

_LOAD = (selectinload(Note.citations).selectinload(Citation.paper),
         selectinload(Note.session), selectinload(Note.message))


class NoteIn(BaseModel):
    title: str = Field("", max_length=300)
    body: str = Field("", max_length=50_000)
    session_id: Optional[uuid.UUID] = None
    message_id: Optional[uuid.UUID] = None  # the answer this note is about
    citation_ids: List[uuid.UUID] = Field(default_factory=list, max_length=100)


class NotePatch(BaseModel):
    title: Optional[str] = Field(None, max_length=300)
    body: Optional[str] = Field(None, max_length=50_000)
    message_id: Optional[uuid.UUID] = None
    citation_ids: Optional[List[uuid.UUID]] = Field(None, max_length=100)


class LegacyIdea(BaseModel):
    """An entry of the data/research_ideas.json file that the Streamlit app wrote."""

    id: str = Field(min_length=1)
    title: str = ""
    description: str = ""
    potential_approach: str = ""
    created_at: str = ""
    sources: List[Any] = Field(default_factory=list)


class ImportResult(BaseModel):
    imported: int
    skipped: int


def _get(db: Session, note_id: uuid.UUID) -> Note:
    return db.scalar(select(Note).where(Note.id == note_id).options(*_LOAD)
                     .execution_options(populate_existing=True))


def _set_citations(db: Session, note: Note, citation_ids: List[uuid.UUID], user: User) -> None:
    """Make these the note's citations, copying any that belong to an answer or another note."""
    found = {c.id: c for c in db.scalars(select(Citation).where(
        Citation.owner_id == user.id, Citation.id.in_(citation_ids)))}
    if len(found) != len(set(citation_ids)):
        raise HTTPException(404, "Citation not found.")
    citations, seen = [], set()
    for citation_id in citation_ids:
        c = found[citation_id]
        if (c.chunk_id, c.excerpt) in seen:
            continue
        seen.add((c.chunk_id, c.excerpt))
        if note.id is None or c.note_id != note.id:
            c = Citation(owner_id=user.id, paper_id=c.paper_id, chunk_id=c.chunk_id, page=c.page,
                         section=c.section, excerpt=c.excerpt)
        c.marker = len(citations) + 1
        citations.append(c)
    note.citations = citations


def _attach_message(db: Session, note: Note, message_id: Optional[uuid.UUID], user: User) -> None:
    if message_id:
        message = owned(db, Message, message_id, user, "Message")
        note.message_id, note.session_id = message.id, message.session_id
    else:
        note.message_id = None


@router.get("", response_model=List[NoteOut])
def list_notes(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Note).where(Note.owner_id == user.id)
                      .order_by(Note.updated_at.desc()).options(*_LOAD)).all()


@router.post("", response_model=NoteOut, status_code=201)
def create_note(body: NoteIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not (body.title.strip() or body.body.strip()):
        raise HTTPException(422, "Write something before saving the note.")
    note = Note(owner_id=user.id, title=body.title.strip(), body=body.body.strip())
    if body.session_id:
        note.session_id = owned(db, ChatSession, body.session_id, user, "Chat").id
    _attach_message(db, note, body.message_id, user)
    _set_citations(db, note, body.citation_ids, user)
    db.add(note)
    db.commit()
    return _get(db, note.id)


@router.patch("/{note_id}", response_model=NoteOut)
def update_note(note_id: uuid.UUID, body: NotePatch, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    note = owned(db, Note, note_id, user, "Note")
    if body.title is not None:
        note.title = body.title.strip()
    if body.body is not None:
        note.body = body.body.strip()
    if not (note.title or note.body):
        raise HTTPException(422, "A note needs a title or some text.")
    if "message_id" in body.model_fields_set:
        _attach_message(db, note, body.message_id, user)
    if body.citation_ids is not None:
        _set_citations(db, note, body.citation_ids, user)
    note.updated_at = datetime.now(timezone.utc)
    db.commit()
    return _get(db, note.id)


@router.delete("/{note_id}", status_code=204)
def delete_note(note_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Delete a note and its links to other notes."""
    db.delete(owned(db, Note, note_id, user, "Note"))
    db.commit()


@router.post("/import", response_model=ImportResult)
def import_ideas(ideas: List[LegacyIdea], user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Turn research ideas saved by the Streamlit app into notes. Importing a file twice adds nothing."""
    rows = []
    for idea in ideas:
        parts = [idea.description.strip()]
        if idea.potential_approach.strip():
            parts.append(f"Potential approach:\n{idea.potential_approach.strip()}")
        if idea.sources:
            parts.append("Sources: " + ", ".join(dict.fromkeys(str(s) for s in idea.sources)))
        try:
            created = datetime.strptime(idea.created_at, "%d %B %Y, %H:%M").astimezone(timezone.utc)
        except ValueError:
            created = datetime.now(timezone.utc)
        rows.append({"id": uuid.uuid4(), "owner_id": user.id, "legacy_id": idea.id,
                     "title": idea.title.strip()[:300], "body": "\n\n".join(p for p in parts if p),
                     "created_at": created, "updated_at": created})
    imported = 0
    if rows:
        imported = len(db.execute(insert(Note).values(rows).on_conflict_do_nothing(
            index_elements=["owner_id", "legacy_id"]).returning(Note.id)).all())
        db.commit()
    return ImportResult(imported=imported, skipped=len(ideas) - imported)
