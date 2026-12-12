"""Turns the [n] markers a model writes into citations of passages that were really retrieved."""
import re
from typing import Any, Dict, List, Tuple

_MARKER = re.compile(r"(?P<gap>[ \t]*)\[\s*(?:passages?\s*)?"
                     r"(?P<numbers>\d+(?:\s*(?:,|;|and|&|-|\u2013)\s*(?:passages?\s*)?\d+)*)\s*\]", re.IGNORECASE)
_RANGE = re.compile(r"(\d+)\s*[-–]\s*(\d+)")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"(])|\n+")  # not before "[", so "It works. [1]" stays together
_WORD = re.compile(r"[a-z0-9]+")
_HEADER = re.compile(r"\APaper: [^\n]*\n")
EXCERPT_CHARS = 320


def _numbers(group: str) -> List[int]:
    expanded = _RANGE.sub(lambda m: ",".join(
        str(n) for n in range(int(m.group(1)), min(int(m.group(2)), int(m.group(1)) + 20) + 1)), group)
    return [int(n) for n in re.findall(r"\d+", expanded)]


def passage_text(content: str) -> str:
    """A chunk without the "Paper: ... | Section: ..." line that was added for indexing."""
    return _HEADER.sub("", content).strip()


def strip_markers(text: str) -> str:
    return _MARKER.sub("", text)


def _words(text: str) -> set:
    return {w for w in _WORD.findall(text.lower()) if len(w) > 3 or w.isdigit()}


def pick_excerpt(content: str, claim: str, limit: int = EXCERPT_CHARS) -> str:
    """The sentences of a passage that overlap most with the claim citing it, verbatim."""
    sentences = [s.strip() for s in _SENTENCE.split(passage_text(content)) if s and s.strip()]
    if not sentences:
        return ""
    wanted = _words(claim)
    best = max(range(len(sentences)), key=lambda i: (len(_words(sentences[i]) & wanted), -i))
    excerpt = sentences[best]
    for following in sentences[best + 1:]:
        if len(excerpt) + len(following) + 1 > limit:
            break
        excerpt += " " + following
    if len(excerpt) > limit:
        excerpt = excerpt[:limit].rsplit(" ", 1)[0]
    return excerpt


def resolve(answer: str, passages: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]]]:
    """Returns the answer with markers renumbered 1, 2, ... in reading order, and their citations.

    A marker that doesn't match a retrieved passage is removed, never guessed at.
    """
    claims: Dict[int, List[str]] = {}
    for sentence in _SENTENCE.split(answer):
        for match in _MARKER.finditer(sentence or ""):
            for n in _numbers(match.group("numbers")):
                claims.setdefault(n, []).append(strip_markers(sentence))

    order: Dict[int, int] = {}

    def renumber(match) -> str:
        out = ""
        for n in dict.fromkeys(_numbers(match.group("numbers"))):
            if 1 <= n <= len(passages):
                out += f"[{order.setdefault(n, len(order) + 1)}]"
        return match.group("gap") + out if out else ""

    text = _MARKER.sub(renumber, answer)
    citations = []
    for n, marker in order.items():
        meta = passages[n - 1]["metadata"]
        citations.append({
            "marker": marker,
            "paper_id": meta["paper_id"],
            "chunk_id": meta["chunk_id"],
            "page": meta["page"],
            "section": meta.get("section") or "",
            "excerpt": pick_excerpt(passages[n - 1]["content"], " ".join(claims.get(n, []))),
        })
    return text.strip(), citations
