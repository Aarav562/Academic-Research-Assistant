"""Background indexing. The papers table is the queue, so queued work survives a restart.

One worker thread in one server process: the embedded Chroma index must not be written to by
several processes at once.
"""
import threading
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import or_, select, update

from api import library, storage
from api.db import new_session
from api.models import Paper
from rag.text_processing import extract_bibliography
from utils.llm import check_inference

_wake = threading.Event()
_stop = threading.Event()
_thread: Optional[threading.Thread] = None


class Unindexable(Exception):
    """The paper can't be indexed. The message is shown to the user."""


def wake() -> None:
    _wake.set()


def recover() -> None:
    """Re-queue papers that were interrupted, or indexed with settings that have since changed."""
    with new_session() as db:
        db.execute(update(Paper).values(status="queued").where(or_(
            Paper.status == "processing",
            (Paper.status == "ready") & (Paper.index_key != library.index_key()))))
        db.commit()


def _claim() -> Optional[uuid.UUID]:
    with new_session() as db:
        paper = db.scalar(select(Paper).where(Paper.status == "queued").order_by(Paper.created_at)
                          .limit(1).with_for_update(skip_locked=True))
        if not paper:
            return None
        paper.status, paper.error = "processing", None
        paper.attempts += 1
        db.commit()
        return paper.id


def _index(owner_id: uuid.UUID, paper_id: uuid.UUID, filename: str) -> dict:
    try:
        data = storage.pdf_path(owner_id, paper_id).read_bytes()
    except FileNotFoundError:
        raise Unindexable("The stored file is missing. Upload the PDF again.")
    try:
        details = extract_bibliography(data)
    except Exception:
        raise Unindexable("This PDF can't be opened. It may be damaged or password-protected.")
    try:
        chunks = library.index_pdf(data, filename, owner_id, paper_id)
    except Exception:
        ok, problem = check_inference()
        if ok:
            raise
        raise Unindexable(problem)
    if not chunks:
        raise Unindexable("No text found. This may be a scanned document.")
    return {**details, "title": chunks[0].metadata["title"], "chunk_count": len(chunks)}


def process_next() -> bool:
    """Index one queued paper. Returns False when the queue is empty."""
    paper_id = _claim()
    if not paper_id:
        return False
    with new_session() as db:
        paper = db.get(Paper, paper_id)
        if not paper:
            return True
        owner_id, filename = paper.owner_id, paper.filename

    try:
        values = {**_index(owner_id, paper_id, filename), "status": "ready", "index_key": library.index_key(),
                  "indexed_at": datetime.now(timezone.utc)}
    except Unindexable as e:
        values = {"status": "failed", "error": str(e)}
    except Exception as e:
        print(f"Indexing paper {paper_id} failed: {type(e).__name__}: {e}")
        values = {"status": "failed", "error": "Something went wrong while indexing this paper."}

    with new_session() as db:
        kept = db.execute(update(Paper).where(Paper.id == paper_id).values(**values)).rowcount
        db.commit()
    if not kept:  # deleted while it was being indexed
        library.remove_paper(owner_id, paper_id)
    return True


def _run() -> None:
    while not _stop.is_set():
        try:
            if process_next():
                continue
        except Exception as e:  # e.g. the database is briefly away; the worker has to outlive it
            print(f"Indexing worker error: {type(e).__name__}: {e}")
        _wake.wait(timeout=10)
        _wake.clear()


def start() -> None:
    global _thread
    _stop.clear()
    recover()
    _thread = threading.Thread(target=_run, name="indexer", daemon=True)
    _thread.start()


def stop() -> None:
    _stop.set()
    _wake.set()
    if _thread:
        _thread.join(timeout=5)
