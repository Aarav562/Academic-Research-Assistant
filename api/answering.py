"""Answers a question in the background and stores the reply with its citations.

The reply exists as a "pending" message from the start, so closing or reloading the page never
loses it: the browser just keeps asking for the chat until the message is done. Meanwhile it can watch
the steps and the answer being written (api/live.py).
"""
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agents.agent import run_ara_agent
from api import library, live
from api.citations import resolve, strip_markers
from api.db import new_session
from api.models import ChatSession, ChatSessionPaper, Citation, Message, Paper
from utils import trace
from utils.llm import ModelBusy, check_inference

_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="answer")
_NOT_FOUND = re.compile(
    r"(couldn.t|could not|can.?t|cannot|unable to|did not|didn.t) (be )?f(i|ou)nd|"
    r"(do|does|did)(n.t| not) (contain|mention|discuss|provide|include|address|state|report)|"
    r"no (relevant |specific )?(information|mention)", re.IGNORECASE)


def recover() -> None:
    """Answers that were being written when the server stopped can't be resumed, only retried."""
    with new_session() as db:
        db.execute(update(Message).where(Message.status == "pending").values(
            status="failed", error="The server restarted before this answer was finished."))
        db.commit()


def papers_in_scope(db: Session, chat: ChatSession) -> List[Paper]:
    """Every paper this chat may use, whatever its status."""
    query = select(Paper).where(Paper.owner_id == chat.owner_id).order_by(Paper.created_at)
    if not chat.all_papers:
        query = query.join(ChatSessionPaper, (ChatSessionPaper.paper_id == Paper.id)
                           & (ChatSessionPaper.session_id == chat.id))
    return list(db.scalars(query))


def submit(message_id: uuid.UUID) -> None:
    live.start(message_id)
    _pool.submit(_run, message_id)


def _run(message_id: uuid.UUID) -> None:
    with trace.recording() as recorded:
        try:
            answer(message_id)
        except ModelBusy as e:
            _update_pending(message_id, status="failed", error=str(e), trace=recorded.to_dict())
        except Exception as e:
            print(f"Answering message {message_id} failed: {type(e).__name__}: {e}")
            ok, problem = check_inference()
            _update_pending(message_id, status="failed", trace=recorded.to_dict(),
                            error="Something went wrong while writing this answer." if ok else problem)
        finally:
            live.finish(message_id)  # after the message is saved: watchers then read it from the chat


def _update_pending(message_id: uuid.UUID, **values) -> None:
    with new_session() as db:
        db.execute(update(Message).where(Message.id == message_id, Message.status == "pending").values(**values))
        db.commit()


def _answered(messages: List[Message]) -> List[Message]:
    """Drop questions whose answer failed, so the model doesn't see two questions in a row."""
    return [m for i, m in enumerate(messages)
            if m.role == "assistant" or (i + 1 < len(messages) and messages[i + 1].role == "assistant")]


def _evidence(tool: str, text: str, passages: List[Any], cited: bool, web_sources: List[Any],
              activities: List[str]) -> str:
    if tool == "search_research_papers":
        if cited:
            return "cited"
        return "insufficient" if not passages or _NOT_FOUND.search(text) else "uncited"
    if tool == "web_search" and web_sources:
        return "web"
    if tool == "calculator" and any("Executed" in a for a in activities):
        return "calculation"
    return "general"


def answer(message_id: uuid.UUID) -> None:
    with new_session() as db:
        message = db.get(Message, message_id)
        if not message or message.status != "pending":
            return
        chat = db.get(ChatSession, message.session_id)
        earlier = list(db.scalars(
            select(Message).where(Message.session_id == chat.id, Message.seq < message.seq,
                                  Message.status == "complete").order_by(Message.seq.desc()).limit(8)))[::-1]
        question = earlier[-1].content
        # Old markers point at passages of an older search, so the model must not see them.
        history = [{"role": m.role, "content": strip_markers(m.content)} for m in _answered(earlier[:-1])]
        papers = [p for p in papers_in_scope(db, chat) if p.status == "ready"]
        owner_id, paper_ids = chat.owner_id, [p.id for p in papers]
        titles = [p.title or p.filename for p in papers]

    def on_activity(steps: List[str]) -> None:
        live.update(message_id, steps=steps)
        _update_pending(message_id, activities=steps)  # for pages that read the chat instead of the stream

    result = run_ara_agent(
        question, history, library=titles,
        retrieve=lambda query: library.search(owner_id, paper_ids, query),
        on_activity=on_activity, on_draft=lambda text: live.update(message_id, text=text))

    tool, text = result["selected_tool"], result["final_answer"]
    passages = result["retrieved_documents"] if tool == "search_research_papers" else []
    citations: List[Dict[str, Any]] = []
    checks = result.get("checks")
    if passages:
        # Sentences the check found unsupported lost their markers; they must not get new ones by word matching.
        text, citations = resolve(text, passages, add_missing=not (checks and checks["unsupported"]))
        for c in citations:
            c["paper_id"] = uuid.UUID(c["paper_id"])
    web_sources = [{"title": s["source"], "url": s["url"]} for s in result["sources"]
                   if str(s.get("url", "")).startswith(("http://", "https://"))]

    with new_session() as db:
        message = db.scalar(select(Message).where(Message.id == message_id, Message.status == "pending")
                            .with_for_update())
        if not message:  # the chat was deleted meanwhile
            return
        # Postgres has the last word on what may be cited: the paper must still exist and be this owner's.
        citable = set(db.scalars(select(Paper.id).where(
            Paper.owner_id == owner_id, Paper.id.in_([c["paper_id"] for c in citations]))
            .with_for_update(read=True, key_share=True)))
        db.add_all(Citation(**c, owner_id=owner_id, message_id=message.id)
                   for c in citations if c["paper_id"] in citable)
        message.content = text
        message.evidence = _evidence(tool, text, passages, bool(citable), web_sources, result["activities"])
        message.web_sources = web_sources
        message.checks = checks
        recorded = trace.current()
        message.trace = recorded.to_dict() if recorded else None
        message.status = "complete"
        db.commit()
