from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from api import usage
from api.auth import current_user
from api.db import get_db
from api.models import User

router = APIRouter(prefix="/api/usage", tags=["usage"])


@router.get("")
def budget(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Questions asked today, and how many are left (left is null when there is no daily limit)."""
    return usage.budget(db, user.id)


@router.get("/summary")
def summary(days: int = Query(7, ge=1, le=usage.MAX_DAYS), offset: int = Query(0, ge=-840, le=840),
            user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Figures added up from this account's answers. ``offset`` is the reader's time zone in minutes ahead of UTC."""
    return usage.summary(db, user.id, days, offset)
