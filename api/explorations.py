"""Turns selected notes into research approaches, in the background, with citations it has checked."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Sequence, Tuple

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, selectinload

from agents.research import LinkText, NoteText, evidence_queries, gather_evidence, propose_approaches
from api import library
from api.citations import check_fact
from api.db import new_session
from api.models import Citation, Exploration, Note, NoteLink, Paper
from api.suggestions import note_name, note_text
from utils.llm import ModelBusy, check_inference

MAX_LINKED_NOTES = 6
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="explore")


class CannotExplore(Exception):
    """The message is shown to the user."""


def recover() -> None:
    with new_session() as db:
        db.execute(update(Exploration).where(Exploration.status == "pending").values(
            status="failed", error="The server restarted before this was finished."))
        db.commit()


def submit(exploration_id: uuid.UUID) -> None:
    _pool.submit(_run, exploration_id)


def _run(exploration_id: uuid.UUID) -> None:
    try:
        explore(exploration_id)
    except (CannotExplore, ModelBusy) as e:
        _fail(exploration_id, str(e))
    except Exception as e:
        print(f"Exploration {exploration_id} failed: {type(e).__name__}: {e}")
        ok, problem = check_inference()
        _fail(exploration_id, "Something went wrong while writing these approaches." if ok else problem)


def _fail(exploration_id: uuid.UUID, error: str) -> None:
    with new_session() as db:
        db.execute(update(Exploration).where(Exploration.id == exploration_id, Exploration.status == "pending")
                   .values(status="failed", error=error))
        db.commit()


def connected_notes(db: Session, owner_id: uuid.UUID, selected: Sequence[uuid.UUID]) -> Tuple[List[Note], List[NoteLink]]:
    """The selected notes first, then the notes their accepted links lead to, and those links."""
    links = list(db.scalars(select(NoteLink).where(
        NoteLink.owner_id == owner_id, NoteLink.status == "accepted",
        or_(NoteLink.source_id.in_(selected), NoteLink.target_id.in_(selected))).order_by(NoteLink.created_at)))
    ids = list(dict.fromkeys([*selected, *(i for l in links for i in (l.source_id, l.target_id))]))[:len(selected) + MAX_LINKED_NOTES]
    found = {n.id: n for n in db.scalars(select(Note).where(Note.owner_id == owner_id, Note.id.in_(ids))
                                         .options(selectinload(Note.citations).selectinload(Citation.paper)))}
    return [found[i] for i in ids if i in found], [l for l in links if l.source_id in found and l.target_id in found]


def resolve_facts(approaches: List[Dict[str, Any]], passages: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Replace the evidence the model named with citations that were checked. Returns (approaches, citations).

    A fact that no retrieved passage states keeps its text but gets no marker, so readers see the gap.
    An approach without a single supported fact is dropped.
    """
    citations: Dict[Tuple[str, str], Dict[str, Any]] = {}
    resolved = []
    for approach in approaches:
        facts = []
        for fact in approach["facts"]:
            match = check_fact(fact["text"], fact["quote"], fact["evidence"], passages)
            marker, text = None, fact["text"]
            if match:
                text = match[2]
                meta = passages[match[0]]["metadata"]
                citation = citations.setdefault((meta["chunk_id"], match[1]), {
                    "marker": len(citations) + 1, "paper_id": uuid.UUID(meta["paper_id"]), "chunk_id": meta["chunk_id"],
                    "page": meta["page"], "section": meta.get("section") or "", "excerpt": match[1]})
                marker = citation["marker"]
            if text not in (f["text"] for f in facts):
                facts.append({"text": text, "marker": marker})
        if any(f["marker"] for f in facts):
            resolved.append({**{k: approach[k] for k in ("question", "why", "test")}, "facts": facts})
    return resolved, list(citations.values())


def explore(exploration_id: uuid.UUID) -> None:
    with new_session() as db:
        exploration = db.get(Exploration, exploration_id)
        if not exploration or exploration.status != "pending":
            return
        owner_id = exploration.owner_id
        notes, links = connected_notes(db, owner_id, [uuid.UUID(n["id"]) for n in exploration.notes if n["selected"]])
        if not notes:
            raise CannotExplore("These notes were deleted.")
        names = {n.id: note_name(n) for n in notes}
        texts: List[NoteText] = [note_text(n) for n in notes]
        link_texts = [LinkText(names[l.source_id], names[l.target_id], l.kind, l.reason) for l in links]
        cited = [c.chunk_id for n in notes for c in n.citations]
        paper_ids = list(db.scalars(select(Paper.id).where(Paper.owner_id == owner_id, Paper.status == "ready")))
        selected = {n["id"] for n in exploration.notes if n["selected"]}

    passages = gather_evidence(
        evidence_queries(texts, link_texts), lambda query, k: library.search(owner_id, paper_ids, query, k, rerank=False),
        first=library.passages(owner_id, paper_ids, cited))
    if not passages:
        raise CannotExplore("Your papers have no passages on these notes. Add a paper about them and try again.")
    for _ in range(2):  # the model writes something else the second time
        approaches, citations = resolve_facts(propose_approaches(texts, link_texts, passages), passages)
        if approaches:
            break
    else:
        raise CannotExplore("None of the model's ideas were backed by your papers. Try again, or select other notes.")

    with new_session() as db:
        exploration = db.scalar(select(Exploration).where(Exploration.id == exploration_id, Exploration.status == "pending")
                                .with_for_update())
        if not exploration:  # deleted meanwhile
            return
        citable = set(db.scalars(select(Paper.id).where(
            Paper.owner_id == owner_id, Paper.id.in_([c["paper_id"] for c in citations])).with_for_update(read=True, key_share=True)))
        db.add_all(Citation(**c, owner_id=owner_id, exploration_id=exploration.id) for c in citations if c["paper_id"] in citable)
        exploration.notes = [{"id": str(n.id), "name": names[n.id], "selected": str(n.id) in selected} for n in notes]
        exploration.approaches, exploration.status = approaches, "complete"
        db.commit()
