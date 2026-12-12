import uuid
from typing import Type, TypeVar

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.models import User

T = TypeVar("T")


def owned(db: Session, model: Type[T], row_id: uuid.UUID, user: User, name: str) -> T:
    """Fetch a row of this user. Someone else's row looks exactly like a missing one."""
    row = db.scalar(select(model).where(model.id == row_id, model.owner_id == user.id))
    if row is None:
        raise HTTPException(404, f"{name} not found.")
    return row
