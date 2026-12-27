import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from api import answering, usage
from api.auth import current_user
from api.db import get_db
from api.models import ChatSession, ChatSessionPaper, Citation, Message, Paper, User
from api.routes.common import owned
from api.schemas import ChatOut, ChatSummary, MessageOut

router = APIRouter(prefix="/api/chats", tags=["chats"])

UNTITLED = "New chat"


class ChatSettings(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    all_papers: Optional[bool] = None
    paper_ids: Optional[List[uuid.UUID]] = Field(None, max_length=1000)  # used when all_papers is false


class Question(BaseModel):
    content: str = Field(min_length=1, max_length=8000)


def _apply(db: Session, chat: ChatSession, body: ChatSettings) -> None:
    if body.title is not None:
        chat.title = body.title.strip() or chat.title
    if body.all_papers is not None:
        chat.all_papers = body.all_papers
    if body.paper_ids is not None:
        wanted = set(body.paper_ids)
        found = set(db.scalars(select(Paper.id).where(Paper.owner_id == chat.owner_id, Paper.id.in_(wanted))))
        if found != wanted:
            raise HTTPException(404, "Paper not found.")
        db.execute(delete(ChatSessionPaper).where(ChatSessionPaper.session_id == chat.id))
        db.add_all(ChatSessionPaper(session_id=chat.id, paper_id=p, owner_id=chat.owner_id) for p in wanted)


def _load(db: Session, chat_id: uuid.UUID, user: User) -> ChatOut:
    chat = owned(db, ChatSession, chat_id, user, "Chat")
    messages = db.scalars(select(Message).where(Message.session_id == chat.id).order_by(Message.seq)
                          .options(selectinload(Message.citations).selectinload(Citation.paper))).all()
    paper_ids = db.scalars(select(ChatSessionPaper.paper_id).where(ChatSessionPaper.session_id == chat.id)).all()
    return ChatOut(id=chat.id, title=chat.title, updated_at=chat.updated_at, all_papers=chat.all_papers,
                   paper_ids=paper_ids, messages=[MessageOut.model_validate(m) for m in messages])


def _require_searchable(db: Session, chat: ChatSession) -> None:
    papers = answering.papers_in_scope(db, chat)
    if papers and not any(p.status == "ready" for p in papers):
        still_indexing = any(p.status in ("queued", "processing") for p in papers)
        raise HTTPException(409, "These papers are still being indexed. Ask again when one is ready."
                            if still_indexing else "None of these papers could be indexed. Retry them or choose others.")


def _commit_pending(db: Session, chat: ChatSession) -> None:
    chat.updated_at = datetime.now(timezone.utc)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Wait for the current answer before asking the next question.")


@router.get("", response_model=List[ChatSummary])
def list_chats(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(ChatSession).where(ChatSession.owner_id == user.id)
                      .order_by(ChatSession.updated_at.desc())).all()


@router.post("", response_model=ChatOut, status_code=201)
def create_chat(body: ChatSettings, user: User = Depends(current_user), db: Session = Depends(get_db)):
    chat = ChatSession(owner_id=user.id, title=UNTITLED, all_papers=True)
    db.add(chat)
    db.flush()
    _apply(db, chat, body)
    db.commit()
    return _load(db, chat.id, user)


@router.get("/{chat_id}", response_model=ChatOut)
def get_chat(chat_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _load(db, chat_id, user)


@router.patch("/{chat_id}", response_model=ChatOut)
def update_chat(chat_id: uuid.UUID, body: ChatSettings, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    _apply(db, owned(db, ChatSession, chat_id, user, "Chat"), body)
    db.commit()
    return _load(db, chat_id, user)


@router.delete("/{chat_id}", status_code=204)
def delete_chat(chat_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Delete a chat. Notes written in it are kept."""
    chat = owned(db, ChatSession, chat_id, user, "Chat")
    db.execute(delete(ChatSession).where(ChatSession.id == chat.id))
    db.commit()


@router.post("/{chat_id}/messages", response_model=ChatOut, status_code=202)
def ask(chat_id: uuid.UUID, body: Question, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Store a question and start answering it. Poll the chat until the reply is no longer pending."""
    chat = owned(db, ChatSession, chat_id, user, "Chat")
    content = body.content.strip()
    if not content:
        raise HTTPException(422, "Type a question first.")
    _require_searchable(db, chat)
    usage.spend(db, user)
    if chat.title == UNTITLED:
        first_line = content.splitlines()[0]
        chat.title = first_line if len(first_line) <= 80 else first_line[:80].rsplit(" ", 1)[0] + "…"
    db.add(Message(owner_id=user.id, session_id=chat.id, role="user", content=content))
    db.flush()  # the question has to come before the reply in the sequence
    reply = Message(owner_id=user.id, session_id=chat.id, role="assistant", status="pending")
    db.add(reply)
    _commit_pending(db, chat)
    answering.submit(reply.id)
    return _load(db, chat_id, user)


@router.post("/{chat_id}/messages/{message_id}/retry", response_model=ChatOut, status_code=202)
def retry(chat_id: uuid.UUID, message_id: uuid.UUID, user: User = Depends(current_user),
          db: Session = Depends(get_db)):
    chat = owned(db, ChatSession, chat_id, user, "Chat")
    message = owned(db, Message, message_id, user, "Message")
    if message.session_id != chat.id:
        raise HTTPException(404, "Message not found.")
    if message.status == "failed":
        _require_searchable(db, chat)
        message.status, message.error, message.activities = "pending", None, []
        _commit_pending(db, chat)
        answering.submit(message.id)
    return _load(db, chat_id, user)
