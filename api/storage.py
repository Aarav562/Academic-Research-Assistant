"""Original PDFs on disk: <data>/papers/<owner id>/<paper id>.pdf, each with its cover as a .jpg beside it."""
import hashlib
import os
import threading
import uuid
from pathlib import Path
from typing import BinaryIO, Optional, Tuple

import pymupdf

from utils import config

_BLOCK = 1024 * 1024
_COVER_WIDTH = 480  # pixels; sharp at the size the app shows it, also on a high-resolution screen
_drawing = threading.Lock()


class UploadRejected(Exception):
    """The file can't be accepted. The message is shown to the user."""


def pdf_path(owner_id: uuid.UUID, paper_id: uuid.UUID) -> Path:
    return config.PAPERS_DIR / str(owner_id) / f"{paper_id}.pdf"


def save_pdf(stream: BinaryIO, owner_id: uuid.UUID, paper_id: uuid.UUID) -> Tuple[str, int]:
    """Store an upload and return (sha256, size). Nothing is left behind if it is rejected."""
    path = pdf_path(owner_id, paper_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    digest, size = hashlib.sha256(), 0
    try:
        with partial.open("wb") as out:
            while block := stream.read(_BLOCK):
                if size == 0 and b"%PDF-" not in block[:1024]:
                    raise UploadRejected("This isn't a PDF file.")
                size += len(block)
                if size > config.MAX_UPLOAD_MB * 1024 * 1024:
                    raise UploadRejected(f"This file is larger than {config.MAX_UPLOAD_MB} MB.")
                digest.update(block)
                out.write(block)
        if size == 0:
            raise UploadRejected("This file is empty.")
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)
    return digest.hexdigest(), size


def cover(owner_id: uuid.UUID, paper_id: uuid.UUID) -> Optional[Path]:
    """The first page as a picture. It is drawn when it is first asked for, then kept. None if it can't be drawn."""
    source = pdf_path(owner_id, paper_id)
    picture = source.with_suffix(".jpg")
    with _drawing:  # a page full of covers asks for all of them at once
        if picture.exists():
            return picture
        partial = picture.with_suffix(".jpg.part")
        try:
            with pymupdf.open(source) as doc:
                page = doc[0]
                zoom = _COVER_WIDTH / page.rect.width
                top = pymupdf.Rect(page.rect)
                top.y1 = min(top.y1, top.y0 + 2 * top.width)  # an endless page would fill the memory
                pixels = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=top, alpha=False)
            partial.write_bytes(pixels.tobytes("jpeg", jpg_quality=82))
            os.replace(partial, picture)
        except Exception as e:  # damaged, password-protected, no pages, or no longer there
            print(f"Could not draw the cover of paper {paper_id}: {type(e).__name__}: {e}")
            partial.unlink(missing_ok=True)
            return None
    return picture


def delete_pdf(owner_id: uuid.UUID, paper_id: uuid.UUID) -> None:
    path = pdf_path(owner_id, paper_id)
    try:
        path.unlink(missing_ok=True)
        path.with_suffix(".jpg").unlink(missing_ok=True)
    except OSError as e:  # Windows refuses while the file is still being read
        print(f"Could not delete the PDF of paper {paper_id}: {e}")
