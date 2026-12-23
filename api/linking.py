"""Links notes that belong together: finds similar notes, then asks the model how each pair relates."""
import hashlib
import uuid
from typing import Dict, List, Sequence, Tuple

import numpy as np
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload, undefer

from agents.research import Excerpt, NoteText, classify_link, common_ground
from api.models import Citation, Note, NoteComparison, NoteLink
from rag.embeddings import get_embedding_function
from utils import config

MAX_COMPARISONS = 2  # per request, so that the page can show how far it is; each one is a call to the model


def note_name(note: Note) -> str:
    return note.title.strip() or note.body.strip().split("\n")[0][:80] or "Untitled note"


def note_text(note: Note) -> NoteText:
    return NoteText(str(note.id), note_name(note), note.body.strip(),
                    tuple(Excerpt(c.paper.title or c.paper.filename, c.page, c.excerpt) for c in note.citations))


def _hash(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()


def _vectors(db: Session, notes: Sequence[Note]) -> Tuple[List[List[float]], Dict[uuid.UUID, str]]:
    """A vector per note, computed only for notes that changed, and the key of each note's text."""
    vectors, keys = [], {}
    for note in notes:
        text = f"{note.title}. {note.body}"[:4000]
        key = keys[note.id] = _hash(config.EMBEDDING_MODEL, text)
        if note.embedding_key == key:
            vectors.append(note.embedding)
            continue
        vectors.append(get_embedding_function().embed_query(text))
        # updated_at stays: to its author, the note hasn't changed.
        db.execute(update(Note).where(Note.id == note.id).values(
            embedding=vectors[-1], embedding_key=key, updated_at=Note.updated_at)
            .execution_options(synchronize_session=False))
    return vectors, keys


def _similar_pairs(notes: Sequence[Note], vectors: List[List[float]]) -> List[Tuple[float, Note, Note]]:
    """Pairs of similar notes, most similar first."""
    if len(notes) < 2:
        return []
    unit = np.array(vectors, dtype=float)
    unit /= np.linalg.norm(unit, axis=1, keepdims=True) + 1e-12
    similarity = unit @ unit.T
    pairs = [(float(similarity[i, j]), notes[i], notes[j]) for i in range(len(notes)) for j in range(i + 1, len(notes))
             if similarity[i, j] >= config.LINK_MIN_SIMILARITY and common_ground(note_text(notes[i]), note_text(notes[j]))]
    return sorted(pairs, key=lambda p: -p[0])


def connect_notes(db: Session, owner_id: uuid.UUID) -> Dict[str, int]:
    """Compare the most similar notes that haven't been compared yet, and link those that belong together.

    Pairs that are linked already, or whose link was deleted, are left alone. ``remaining`` says how many
    pairs are left for the next call.
    """
    # Links that an earlier version only suggested.
    found = db.execute(update(NoteLink).where(NoteLink.owner_id == owner_id, NoteLink.status == "suggested")
                       .values(status="accepted")).rowcount
    notes = [n for n in db.scalars(select(Note).where(Note.owner_id == owner_id).options(
        undefer(Note.embedding), selectinload(Note.citations).selectinload(Citation.paper)))
        if n.title.strip() or n.body.strip()]
    vectors, keys = _vectors(db, notes)
    linked = {frozenset(pair) for pair in db.execute(
        select(NoteLink.source_id, NoteLink.target_id).where(NoteLink.owner_id == owner_id))}
    compared = {(c.first_id, c.second_id): c.text_key for c in
                db.scalars(select(NoteComparison).where(NoteComparison.owner_id == owner_id))}
    db.commit()  # keeps the vectors, and frees the connection while the model is working

    waiting = []
    for similarity, a, b in _similar_pairs(notes, vectors):
        a, b = sorted((a, b), key=lambda n: n.id)
        key = _hash(keys[a.id], keys[b.id])
        if frozenset((a.id, b.id)) not in linked and compared.get((a.id, b.id)) != key:
            waiting.append((similarity, a, b, key))
    for similarity, a, b, key in waiting[:MAX_COMPARISONS]:
        link = classify_link(note_text(a), note_text(b))
        if link:
            found += len(db.execute(insert(NoteLink).values(
                id=uuid.uuid4(), owner_id=owner_id, source_id=uuid.UUID(link.source_id), target_id=uuid.UUID(link.target_id),
                kind=link.kind, reason=link.reason, status="accepted", origin="ai", similarity=round(similarity, 3),
            ).on_conflict_do_nothing().returning(NoteLink.id)).all())
        db.execute(insert(NoteComparison).values(first_id=a.id, second_id=b.id, owner_id=owner_id, text_key=key)
                   .on_conflict_do_update(index_elements=["first_id", "second_id"], set_={"text_key": key}))
        db.commit()
    done = min(len(waiting), MAX_COMPARISONS)
    return {"compared": done, "linked": found, "remaining": len(waiting) - done}
