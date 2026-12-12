"""Original PDFs on disk: <data>/papers/<owner id>/<paper id>.pdf."""
import hashlib
import os
import uuid
from pathlib import Path
from typing import BinaryIO, Tuple

from utils import config

_BLOCK = 1024 * 1024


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


def delete_pdf(owner_id: uuid.UUID, paper_id: uuid.UUID) -> None:
    try:
        pdf_path(owner_id, paper_id).unlink(missing_ok=True)
    except OSError as e:  # Windows refuses while the file is still being read
        print(f"Could not delete the PDF of paper {paper_id}: {e}")
