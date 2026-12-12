import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from api import explorations
from api.auth import current_user
from api.db import get_db
from api.models import Citation, Exploration, Note, Paper, User
from api.routes.common import owned
from api.schemas import ExplorationOut
from api.suggestions import note_name

router = APIRouter(prefix="/api/explorations", tags=["explorations"])

_LOAD = selectinload(Exploration.citations).selectinload(Citation.paper)


class ExploreIn(BaseModel):
    note_ids: List[uuid.UUID] = Field(min_length=1, max_length=10)


def _start(db: Session, exploration: Exploration, user: User) -> Exploration:
    if not db.scalar(select(Paper.id).where(Paper.owner_id == user.id, Paper.status == "ready").limit(1)):
        raise HTTPException(409, "Add a paper first. Approaches are built on passages from your papers.")
    exploration.status, exploration.error = "pending", None
    db.add(exploration)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Wait for the current approaches before starting new ones.")
    explorations.submit(exploration.id)
    return _get(db, exploration.id)


def _get(db: Session, exploration_id: uuid.UUID) -> Exploration:
    return db.scalar(select(Exploration).where(Exploration.id == exploration_id).options(_LOAD)
                     .execution_options(populate_existing=True))


@router.get("", response_model=List[ExplorationOut])
def list_explorations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Exploration).where(Exploration.owner_id == user.id)
                      .order_by(Exploration.created_at.desc()).limit(50).options(_LOAD)).all()


@router.post("", response_model=ExplorationOut, status_code=202)
def explore(body: ExploreIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Start looking for research approaches. Poll the list until this one is no longer pending."""
    notes = [owned(db, Note, note_id, user, "Note") for note_id in dict.fromkeys(body.note_ids)]
    return _start(db, Exploration(owner_id=user.id, notes=[
        {"id": str(n.id), "name": note_name(n), "selected": True} for n in notes]), user)


@router.post("/{exploration_id}/retry", response_model=ExplorationOut, status_code=202)
def retry(exploration_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    exploration = owned(db, Exploration, exploration_id, user, "Exploration")
    return _start(db, exploration, user) if exploration.status == "failed" else _get(db, exploration.id)


@router.delete("/{exploration_id}", status_code=204)
def delete_exploration(exploration_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    exploration = owned(db, Exploration, exploration_id, user, "Exploration")
    db.execute(delete(Exploration).where(Exploration.id == exploration.id))
    db.commit()
