import uuid
from typing import List

import pymupdf
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api import indexing, library, storage
from api.auth import current_user
from api.db import get_db
from api.models import Paper, User
from api.routes.common import owned
from api.schemas import PaperOut

router = APIRouter(prefix="/api/papers", tags=["papers"])


@router.get("", response_model=List[PaperOut])
def list_papers(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Paper).where(Paper.owner_id == user.id).order_by(Paper.created_at.desc())).all()


@router.post("", response_model=PaperOut, status_code=202)
def upload_paper(file: UploadFile, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Store a PDF and queue it for indexing.

    Uploading a file that is already there returns the existing paper, and retries it if it failed.
    """
    paper_id = uuid.uuid4()
    try:
        sha256, size = storage.save_pdf(file.file, user.id, paper_id)
    except storage.UploadRejected as e:
        raise HTTPException(422, str(e))

    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1].replace("\x00", "").strip()[:255]
    paper = Paper(id=paper_id, owner_id=user.id, filename=name or "paper.pdf", sha256=sha256, size_bytes=size)
    db.add(paper)
    try:
        db.commit()
    except IntegrityError:  # (owner, sha256) already exists
        db.rollback()
        paper = db.scalar(select(Paper).where(Paper.owner_id == user.id, Paper.sha256 == sha256).with_for_update())
        if paper is None:
            storage.delete_pdf(user.id, paper_id)
            raise HTTPException(409, "This paper was just deleted. Upload it again.")
        stored = storage.pdf_path(user.id, paper.id)
        if stored.exists():
            storage.delete_pdf(user.id, paper_id)
        else:
            storage.pdf_path(user.id, paper_id).replace(stored)
        if paper.status == "failed":
            paper.status, paper.error = "queued", None
        db.commit()
    indexing.wake()
    return paper


@router.post("/{paper_id}/retry", response_model=PaperOut, status_code=202)
def retry_paper(paper_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    paper = owned(db, Paper, paper_id, user, "Paper")
    if paper.status == "failed":
        paper.status, paper.error = "queued", None
        db.commit()
        indexing.wake()
    return paper


@router.delete("/{paper_id}", status_code=204)
def delete_paper(paper_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Delete a paper, its index entries, and every citation of it."""
    db.delete(owned(db, Paper, paper_id, user, "Paper"))
    db.commit()
    # From here on nothing can reach the leftovers: searches only cover papers that are in Postgres.
    storage.delete_pdf(user.id, paper_id)
    try:
        library.remove_paper(user.id, paper_id)
    except Exception as e:
        print(f"Could not remove paper {paper_id} from the index: {type(e).__name__}: {e}")


@router.get("/{paper_id}/file")
def paper_file(paper_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    paper = owned(db, Paper, paper_id, user, "Paper")
    path = storage.pdf_path(user.id, paper.id)
    if not path.exists():
        raise HTTPException(404, "The stored file is missing. Upload the PDF again.")
    return FileResponse(path, media_type="application/pdf", filename=paper.filename,
                        content_disposition_type="inline", headers={"Cache-Control": "private, no-cache"})


@router.get("/{paper_id}/cover")
def paper_cover(paper_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The first page as a small picture."""
    paper = owned(db, Paper, paper_id, user, "Paper")
    picture = storage.cover(user.id, paper.id)
    if not picture:
        raise HTTPException(404, "This paper has no cover.")
    return FileResponse(picture, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/{paper_id}/locate")
def locate_excerpt(paper_id: uuid.UUID, page: int = Query(ge=1), text: str = Query(max_length=2000),
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Where an excerpt sits on a page, as [left, top, width, height] fractions of the page size."""
    paper = owned(db, Paper, paper_id, user, "Paper")
    path = storage.pdf_path(user.id, paper.id)
    if not path.exists():
        return {"rects": []}
    with pymupdf.open(path) as doc:
        if page > len(doc):
            return {"rects": []}
        pdf_page = doc[page - 1]
        found = pdf_page.search_for(text, flags=pymupdf.TEXT_DEHYPHENATE)
        if not found:  # the excerpt was cleaned up for reading, so it may only match the page in pieces
            words = text.split()
            pieces = [" ".join(words[i:i + 8]) for i in range(0, len(words), 8)]
            found = [rect for piece in pieces if len(piece) > 12
                     for rect in pdf_page.search_for(piece, flags=pymupdf.TEXT_DEHYPHENATE)[:2]]
        box = pdf_page.rect
        return {"rects": [[(r.x0 - box.x0) / box.width, (r.y0 - box.y0) / box.height,
                           r.width / box.width, r.height / box.height] for r in found]}
