import uuid
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.auth import current_user
from api.db import get_db
from api.models import Note, NoteLink, User
from api.routes.common import owned
from api.schemas import LinkOut

router = APIRouter(prefix="/api/links", tags=["links"])

Kind = Literal["same_dataset", "compares_methods", "addresses_limitation", "supports", "contradicts"]


class LinkIn(BaseModel):
    source_id: uuid.UUID
    target_id: uuid.UUID
    kind: Kind
    reason: str = Field(min_length=1, max_length=2000)


class LinkPatch(BaseModel):
    kind: Optional[Kind] = None
    reason: Optional[str] = Field(None, min_length=1, max_length=2000)
    status: Optional[Literal["accepted", "dismissed"]] = None


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "These notes already have this kind of link.")


@router.get("", response_model=List[LinkOut])
def list_links(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Accepted links and open suggestions."""
    return db.scalars(select(NoteLink).where(NoteLink.owner_id == user.id, NoteLink.status != "dismissed")
                      .order_by(NoteLink.created_at)).all()


@router.post("", response_model=LinkOut, status_code=201)
def create_link(body: LinkIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.source_id == body.target_id:
        raise HTTPException(422, "Choose two different notes.")
    pair = [owned(db, Note, note_id, user, "Note").id for note_id in (body.source_id, body.target_id)]
    # Linking by hand what was only suggested, or was dismissed earlier, revives that row.
    link = db.scalar(select(NoteLink).where(
        NoteLink.owner_id == user.id, NoteLink.kind == body.kind, NoteLink.status != "accepted",
        NoteLink.source_id.in_(pair), NoteLink.target_id.in_(pair)))
    if not link:
        link = NoteLink(owner_id=user.id, kind=body.kind)
        db.add(link)
    link.source_id, link.target_id = pair
    link.reason, link.status, link.origin, link.confidence = body.reason.strip(), "accepted", "manual", None
    _commit(db)
    return link


@router.patch("/{link_id}", response_model=LinkOut)
def update_link(link_id: uuid.UUID, body: LinkPatch, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    """Edit a link, or accept or dismiss a suggestion."""
    link = owned(db, NoteLink, link_id, user, "Link")
    for field in body.model_fields_set:
        if (value := getattr(body, field)) is not None:
            setattr(link, field, value.strip())
    _commit(db)
    return link


@router.delete("/{link_id}", status_code=204)
def delete_link(link_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(owned(db, NoteLink, link_id, user, "Link"))
    db.commit()
