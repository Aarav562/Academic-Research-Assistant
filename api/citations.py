"""Turns the [n] markers a model writes into citations of passages that were really retrieved."""
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

from rag.text_processing import passage_text

_MARKER = re.compile(r"(?P<gap>[ \t]*)\[\s*(?:passages?\s*)?"
                     r"(?P<numbers>\d+(?:\s*(?:,|;|and|&|-|\u2013)\s*(?:passages?\s*)?\d+)*)\s*\]", re.IGNORECASE)
_RANGE = re.compile(r"(\d+)\s*[-–]\s*(\d+)")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"(])|\n+")  # not before "[", so "It works. [1]" stays together
_WORD = re.compile(r"[a-z0-9]+")
EXCERPT_CHARS = 320


def _numbers(group: str) -> List[int]:
    expanded = _RANGE.sub(lambda m: ",".join(
        str(n) for n in range(int(m.group(1)), min(int(m.group(2)), int(m.group(1)) + 20) + 1)), group)
    return [int(n) for n in re.findall(r"\d+", expanded)]


def strip_markers(text: str) -> str:
    return _MARKER.sub("", text)


def _tokens(text: str) -> List[str]:
    return _WORD.findall(unicodedata.normalize("NFKC", text).lower())  # PDFs spell "fi" as one character


def _words(text: str) -> set:
    return {w for w in _tokens(text) if len(w) > 3 or w.isdigit()}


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


def _better_passage(claim: str, cited: int, passage_words: List[set]) -> int:
    """The passage a claim should cite: the one the model named, unless another clearly fits better.

    Small models often get the statement right and the number wrong. Another passage only wins if it
    contains most of the claim's words and the named one lacks a good part of them.
    """
    words = _words(claim)
    if len(words) < 4:
        return cited
    support = [len(words & p) / len(words) for p in passage_words]
    best = max(range(len(support)), key=lambda i: support[i])
    if support[best] >= 0.6 and support[best] - support[cited - 1] >= 0.25:
        return best + 1
    return cited


def _cite_uncited(answer: str, passage_words: List[set]) -> str:
    """Add markers to an answer that has none, wherever a passage plainly states the same thing.

    The bar is high on purpose: most of the sentence's words and every number in it. What doesn't
    clear it stays uncited, and the reader is told so.
    """
    out, start = [], 0
    for end in [m.end() for m in _SENTENCE.finditer(answer)] + [len(answer)]:
        sentence, start = answer[start:end], end
        words = _words(sentence)
        numbers = {w for w in words if w.isdigit()}
        support = [len(words & p) / len(words) if numbers <= p else 0.0 for p in passage_words] if len(words) >= 5 else []
        if support and max(support) >= 0.7:
            sentence = re.sub(r"([.!?]?)(\s*)\Z", rf" [{support.index(max(support)) + 1}]\1\2", sentence, count=1)
        out.append(sentence)
    return "".join(out)


def resolve(answer: str, passages: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]]]:
    """Returns the answer with markers renumbered 1, 2, ... in reading order, and their citations.

    A marker that doesn't match a retrieved passage is removed, never guessed at.
    """
    # "According to passage [2]": readers see citations, not passages.
    answer = re.sub(r"\b(?:the )?passage(s?)(?=\s*\[\s*\d)", r"the source\1", answer, flags=re.IGNORECASE)
    answer = re.sub(r"(\A|[.!?]\s+|\n\s*)the source", r"\1The source", answer)

    passage_words = [_words(passage_text(p["content"])) for p in passages]
    if passages and not any(1 <= n <= len(passages) for m in _MARKER.finditer(answer) for n in _numbers(m.group("numbers"))):
        answer = _cite_uncited(strip_markers(answer), passage_words)

    sentence_ends = [m.start() for m in _SENTENCE.finditer(answer)] + [len(answer)]
    order: Dict[int, int] = {}
    claims: Dict[int, List[str]] = {}

    def renumber(match) -> str:
        position = match.start("numbers")
        end = next(e for e in sentence_ends if e >= position)
        start = max((e for e in sentence_ends if e < position), default=0)
        claim = strip_markers(answer[start:end]).strip()
        out = []
        for n in _numbers(match.group("numbers")):
            if 1 <= n <= len(passages):
                n = _better_passage(claim, n, passage_words)
                claims.setdefault(n, []).append(claim)
                out.append(f"[{order.setdefault(n, len(order) + 1)}]")
        return match.group("gap") + "".join(dict.fromkeys(out)) if out else ""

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
            "excerpt": pick_excerpt(passages[n - 1]["content"], " ".join(claims[n])),
        })
    return text.strip(), citations


def _contains(passage: str, quote: str) -> bool:
    """Whether the quote is in the passage, give or take a word or two."""
    words, wanted = _tokens(passage), _tokens(quote)
    if len(wanted) < 4:
        return False
    matches = (sum(a == b for a, b in zip(wanted, words[i:])) for i in range(len(words)))
    return max(matches, default=0) >= 0.85 * len(wanted)


def _same_point(fact: str, quote: str) -> bool:
    """Whether a quote can be what a fact restates: its numbers are there, and most of its words."""
    words, quoted = _words(fact), _words(quote)
    if not {w for w in words if w.isdigit()} <= quoted:
        return False
    stems = {w[:5] for w in quoted}
    return bool(words) and sum(w[:5] in stems for w in words) >= 0.6 * len(words)


def check_fact(fact: str, quote: str, named: Optional[int], passages: Sequence[Dict[str, Any]]) -> Optional[Tuple[int, str]]:
    """Find the passage that states a fact. Returns its position and the excerpt to show, or None.

    The quote has to be in a retrieved passage, normally the one the model named. Without a usable
    quote, the named passage still counts if it plainly states the fact itself.
    """
    order = sorted(range(len(passages)), key=lambda i: i != named)
    if _same_point(fact, quote):
        for i in order:
            if _contains(passage_text(passages[i]["content"]), quote):
                return i, pick_excerpt(passages[i]["content"], quote)
    words = _words(fact)
    if named is not None and len(words) >= 5:
        support = _words(passage_text(passages[named]["content"]))
        if {w for w in words if w.isdigit()} <= support and len(words & support) >= 0.7 * len(words):
            return named, pick_excerpt(passages[named]["content"], fact)
    return None
