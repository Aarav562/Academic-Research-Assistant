"""Finds relationships between notes, and turns linked notes into research approaches.

The model only ever proposes. What it says about a note or a paper has to point at words that are
really there, and the code here checks that they are.
"""
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from agents.prompts import REFERENCE_MARKER
from rag.text_processing import passage_text
from utils.config import RESEARCH_MODEL
from utils.llm import get_llm, parse_json_object

_WORD = re.compile(r"\w+")
_NAME = re.compile(r"(?<=\s)[A-Z]\w*|\b\w+[A-Z]\w*")  # capitalized words, except the first of a sentence
_COMMON = set("about after also been before does each every from have into keep keeps more most much only over some such than "
              "that their them then there these they this those through very what when where which while with without".split())


@dataclass(frozen=True)
class Excerpt:
    """A passage attached to a note."""

    paper: str
    page: int
    text: str


@dataclass(frozen=True)
class NoteText:
    id: str
    name: str
    body: str
    excerpts: Tuple[Excerpt, ...] = field(default=())

    def describe(self, limit: int = 1200) -> str:
        lines = [f"Title: {self.name}", f"Text: {self.body[:limit]}"]
        lines += [f'From "{e.paper}": {e.text[:400]}' for e in self.excerpts[:3]]
        return "\n".join(lines)

    def words(self) -> set:
        return set(_WORD.findall(" ".join([self.name, self.body, *(e.text for e in self.excerpts)]).lower()))


def common_ground(a: NoteText, b: NoteText) -> bool:
    """Whether two notes use at least one content word in common. Alike in tone only is not enough."""
    def stems(note: NoteText) -> set:
        return {w[:6] for w in _WORD.findall(f"{note.name} {note.body}".lower()) if len(w) > 3 and w not in _COMMON}

    return bool(stems(a) & stems(b))


@dataclass(frozen=True)
class ProposedLink:
    source_id: str
    target_id: str
    kind: str
    reason: str


LINK_PROMPT = """You help a researcher connect notes about papers. Say what each note is, then how the two relate.

A note is one of:
- "problem": it describes something slow, costly, wrong or missing.
- "method": it describes how something works.
- "finding": it reports a result or makes a claim.
- "data": it says which datasets were used.

The relationship is one of:
- "same_dataset": both notes name the same dataset or benchmark.
- "addresses_limitation": one note is a problem, the other is a method that avoids that same problem.
- "compares_methods": both notes are methods for the same task.
- "supports": both notes say the same thing about the same question.
- "contradicts": both notes answer the same question, with opposite answers.
- "none": they are about different questions, or only share a topic or a paper.

Examples:
A: "Dropout slows convergence: training takes two to three times longer." B: "Batch normalization allows higher learning rates, so networks converge in fewer steps."
{{"a_is": "problem", "b_is": "method", "relationship": "addresses_limitation", "dataset": "", "reason": "Batch normalization speeds up convergence, which dropout slows down."}}
A: "ResNet reaches 3.57% top-5 error on ImageNet." B: "We train AlexNet on ImageNet LSVRC-2010."
{{"a_is": "finding", "b_is": "data", "relationship": "same_dataset", "dataset": "ImageNet", "reason": "Both train and test on ImageNet."}}
A: "Larger batches hurt generalization." B: "With a tuned learning rate, batch size has no effect on generalization."
{{"a_is": "finding", "b_is": "finding", "relationship": "contradicts", "dataset": "", "reason": "They disagree on whether large batches hurt generalization."}}
A: "Training GANs is unstable and often collapses." B: "GAN training frequently fails because the generator collapses to a few modes."
{{"a_is": "problem", "b_is": "problem", "relationship": "supports", "dataset": "", "reason": "Both report that GAN training collapses."}}
A: "R-CNN classifies each region proposal separately." B: "YOLO predicts all boxes in one pass over the image."
{{"a_is": "method", "b_is": "method", "relationship": "compares_methods", "dataset": "", "reason": "Both detect objects, one region by region and one in a single pass."}}
A: "ResNet adds skip connections." B: "ResNet was trained on 8 GPUs."
{{"a_is": "method", "b_is": "finding", "relationship": "none", "dataset": "", "reason": ""}}

Now these two notes:
A: {a}

B: {b}

Reply with the JSON object. "reason" is one sentence that names what connects the notes; don't write "note A" or "note B"."""

_ROLES = ("problem", "method", "finding", "data")
_KINDS = ("same_dataset", "addresses_limitation", "compares_methods", "supports", "contradicts")
_LINK_SCHEMA = {
    "type": "object",
    "properties": {
        "a_is": {"type": "string", "enum": list(_ROLES)},
        "b_is": {"type": "string", "enum": list(_ROLES)},
        "relationship": {"type": "string", "enum": [*_KINDS, "none"]},
        "dataset": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["a_is", "b_is", "relationship", "dataset", "reason"],
    "additionalProperties": False,
}


def ask_json(prompt: str, schema: Dict[str, Any], temperature: float = 0.0) -> Optional[Dict[str, Any]]:
    return parse_json_object(get_llm(temperature=temperature, schema=schema, model=RESEARCH_MODEL).invoke(prompt).content)


def _consistent_kind(reply: Dict[str, Any], a: NoteText, b: NoteText) -> Optional[str]:
    """The relationship the model named, if it fits what the model said about the two notes.

    Small models see a relationship almost everywhere, but then describe notes that can't have it.
    """
    kind, roles = reply.get("relationship"), {reply.get("a_is"), reply.get("b_is")}
    if kind == "same_dataset":
        name = set(_WORD.findall(str(reply.get("dataset") or "").lower()))
        return kind if name and name <= a.words() and name <= b.words() else None
    if kind in ("addresses_limitation", "contradicts") and roles == {"problem", "method"}:
        return "addresses_limitation"  # "slow" against "fast" is called a contradiction now and then
    if kind == "compares_methods":
        return kind if roles == {"method"} else None
    if kind == "contradicts":
        return kind if "method" not in roles else None
    if kind == "supports":
        # "Both report results on SQuAD" must hold for both.
        names = {n.lower() for n in _NAME.findall(str(reply.get("reason") or ""))}
        return kind if "method" not in roles and names <= a.words() and names <= b.words() else None
    return None


def classify_link(a: NoteText, b: NoteText) -> Optional[ProposedLink]:
    """The relationship between two notes, or None if there is none worth showing."""
    reply = ask_json(LINK_PROMPT.format(a=a.describe(), b=b.describe()), _LINK_SCHEMA) or {}
    kind, reason = _consistent_kind(reply, a, b), str(reply.get("reason") or "").strip()
    if not kind or not reason:
        return None
    if kind == "addresses_limitation" and reply["a_is"] == "problem":
        a, b = b, a  # the method is the one that addresses something
    return ProposedLink(a.id, b.id, kind, reason[:500])


@dataclass(frozen=True)
class LinkText:
    source: str  # note names
    target: str
    kind: str
    reason: str

    def describe(self) -> str:
        return f'"{self.source}" {_PHRASES[self.kind]} "{self.target}": {self.reason}'


_PHRASES = {
    "same_dataset": "uses the same dataset as", "compares_methods": "compares methods with",
    "addresses_limitation": "addresses a limitation in", "supports": "supports", "contradicts": "contradicts",
}

APPROACH_PROMPT = """You help a researcher decide what to study next. You get their notes, how the notes are connected, \
and numbered evidence from their papers. Propose {count} different research approaches.

For each approach give:
- "facts": the 2 or 3 facts it builds on. "evidence" is the ID of the passage that states the fact, "quote" is the \
sentence copied from that passage, and "text" says the same in your own words. For a fact that no passage states, use \
evidence "none" and an empty quote.
- "question": one research question or hypothesis about something these papers did not test: a new combination, \
condition, dataset or trade-off. It must be possible that the answer is no.
- "why": one sentence on how the question follows from the notes and their connection. Call the notes by their titles.
- "test": two or three sentences. Name the data, the methods to compare and what to measure. End with the result that \
would prove the idea wrong.

Example from another field, for notes titled "YOLO predicts per grid cell" and "Small objects in COCO":
{{"facts": [{{"evidence": "E2", "quote": "Our model struggles with small objects that appear in groups, such as flocks of birds.", \
"text": "YOLO has trouble with groups of small objects."}}], \
"question": "Does a finer grid close YOLO's accuracy gap on small objects without losing its speed advantage?", \
"why": "\"YOLO predicts per grid cell\" explains the weakness that \"Small objects in COCO\" measures, and the grid size is the part that can be changed.", \
"test": "Train YOLO with 7x7, 14x14 and 28x28 grids on COCO. Compare average precision on small objects and frames per second. \
If precision on small objects stays flat as the grid gets finer, the idea is wrong."}}

NOTES
{notes}

CONNECTIONS
{links}

EVIDENCE
{evidence}

Now propose {count} approaches from these notes, connections and evidence. Use evidence IDs only in the "evidence" fields."""

_ID_LIST = r"(?:evidence\s*)?\[?\bE\d+\b\]?(?:(?:\s*,\s*|\s*,?\s+and\s+)(?:evidence\s*)?\[?\bE\d+\b\]?)*"
_ID_CLAUSE = re.compile(rf"\s*(?:,?\s*\(?\bas\s+\w+\s+(?:in|by)\s+{_ID_LIST}\)?|(?<!evidence)[(\[]\s*{_ID_LIST}\s*[)\]])", re.IGNORECASE)
_ID = re.compile(r"['\"\u2018\u201c]?(?:evidence\s*)?\[?\bE(\d+)\b\]?['\"\u2019\u201d]?", re.IGNORECASE)


def _without_ids(text: str, papers: Sequence[str]) -> str:
    """Readers don't know what E3 is. Drop "as stated in E3", and name the paper anywhere else."""
    def name(match) -> str:
        n = int(match.group(1))
        return f'"{papers[n - 1]}"' if 1 <= n <= len(papers) else "the papers"

    return _ID.sub(name, _ID_CLAUSE.sub("", text)).strip()


def _approach_schema(evidence_ids: Sequence[str], count: int) -> Dict[str, Any]:
    def record(**properties):
        return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}

    text = {"type": "string"}
    fact = record(evidence={"type": "string", "enum": [*evidence_ids, "none"]}, quote=text, text=text)
    approach = record(facts={"type": "array", "items": fact, "minItems": 1, "maxItems": 3},
                      question=text, why=text, test=text)
    return record(approaches={"type": "array", "items": approach, "minItems": 1, "maxItems": count})


def evidence_queries(notes: Sequence[NoteText], links: Sequence[LinkText]) -> List[str]:
    """What to look up in the papers: each connection first, since it says why notes belong together."""
    return [f"{l.source} {_PHRASES[l.kind]} {l.target}. {l.reason}"[:500] for l in links] + \
           [f"{n.name}. {n.body}"[:500] for n in notes]


def gather_evidence(queries: Sequence[str], search: Callable[[str, int], List[Dict[str, Any]]],
                    first: Sequence[Dict[str, Any]] = (), limit: int = 10) -> List[Dict[str, Any]]:
    """Passages for all queries, taking the best of each in turn so that no single note crowds out the others."""
    found = {p["metadata"]["chunk_id"]: p for p in first[:limit // 2]}
    results = [search(q, 5) for q in queries]
    for rank in range(5):
        for passages in results:
            if rank < len(passages) and len(found) < limit:
                found.setdefault(passages[rank]["metadata"]["chunk_id"], passages[rank])
    return list(found.values())


def propose_approaches(notes: Sequence[NoteText], links: Sequence[LinkText], passages: Sequence[Dict[str, Any]],
                       count: int = 3) -> List[Dict[str, Any]]:
    """Research approaches as the model wrote them.

    A fact's "evidence" is a position in ``passages`` or None. Nobody has checked yet whether the
    quote is in that passage; see api.citations.check_fact.
    """
    ids = [f"E{i}" for i in range(1, len(passages) + 1)]
    prompt = APPROACH_PROMPT.format(
        count=count,
        notes="\n".join(f'"{n.name}": {n.body[:800]}' for n in notes),
        links="\n".join(l.describe() for l in links) or "None yet.",
        evidence="\n\n".join(
            f'[{i}] {p["metadata"].get("title") or p["metadata"]["source"]}, page {p["metadata"]["page"]}\n'
            + REFERENCE_MARKER.sub(r"(ref. \1)", passage_text(p["content"])) for i, p in zip(ids, passages)) or "None.")
    reply = ask_json(prompt, _approach_schema(ids, count), temperature=0.4) or {}
    papers = [p["metadata"].get("title") or p["metadata"]["source"] for p in passages]
    approaches = []
    for a in reply.get("approaches") or []:
        approach = {k: _without_ids(str(a.get(k) or ""), papers) for k in ("question", "why", "test")}
        facts = [{"text": str(f.get("text") or f.get("quote") or "").strip(), "quote": str(f.get("quote") or "").strip(),
                  "evidence": ids.index(f["evidence"]) if f.get("evidence") in ids else None}
                 for f in a.get("facts") or []]
        if approach["question"] and approach["test"]:
            approaches.append({**approach, "facts": [f for f in facts if f["text"]]})
    return approaches
