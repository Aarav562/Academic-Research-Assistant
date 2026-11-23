"""Retrieval metrics (deterministic) and generation metrics (LLM-as-judge)."""
import math
import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Sequence

KS = (1, 3, 5, 8, 10)
PRIMARY_K = 8


# ------------------------------------------------------------------ helpers
def normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def evidence_coverage(evidence: str, chunk_text: str) -> float:
    """Fraction of the evidence quote found contiguously in the chunk.

    Compared without spaces/punctuation so raw PDF text ("pre-
trained") and
    cleaned text ("pretrained") are treated identically."""
    ev, ch = normalize(evidence).replace(" ", ""), normalize(chunk_text).replace(" ", "")
    if not ev:
        return 0.0
    if ev in ch:
        return 1.0
    m = SequenceMatcher(None, ev, ch, autojunk=False).find_longest_match(0, len(ev), 0, len(ch))
    return m.size / len(ev)


def covers(chunk: Dict[str, Any], gold: Dict[str, Any], threshold: float = 0.5) -> bool:
    """A retrieved chunk covers a gold item if it is from the same paper+page and,
    when a verified evidence quote exists, contains at least half of it."""
    meta = chunk["metadata"]
    if meta.get("source") != gold["source"] or int(meta.get("page", -1)) != int(gold["page"]):
        return False
    if gold.get("evidence"):
        return evidence_coverage(gold["evidence"], chunk["content"]) >= threshold
    return True


def same_page(chunk: Dict[str, Any], gold_items: Sequence[Dict[str, Any]]) -> bool:
    meta = chunk["metadata"]
    return any(meta.get("source") == g["source"] and int(meta.get("page", -1)) == int(g["page"]) for g in gold_items)


# --------------------------------------------------------- retrieval metrics
def retrieval_metrics(retrieved: List[Dict[str, Any]], gold: List[Dict[str, Any]], ks: Sequence[int] = KS) -> Dict[str, float]:
    """Per-question retrieval metrics. ``retrieved`` is ranked best-first."""
    out: Dict[str, float] = {}
    # position (0-based) at which each gold item is first covered
    first_hit = []
    for g in gold:
        pos = next((i for i, c in enumerate(retrieved) if covers(c, g)), None)
        first_hit.append(pos)

    first_rel = min((p for p in first_hit if p is not None), default=None)
    for k in ks:
        covered = [p is not None and p < k for p in first_hit]
        out[f"hit@{k}"] = float(any(covered))
        out[f"recall@{k}"] = sum(covered) / len(gold)
        top = retrieved[:k]
        out[f"precision@{k}"] = sum(same_page(c, gold) for c in top) / k
        # nDCG with each gold item credited once, at its first covering position
        dcg = sum(1.0 / math.log2(p + 2) for p in first_hit if p is not None and p < k)
        idcg = sum(1.0 / math.log2(i + 2) for i in range(min(len(gold), k)))
        out[f"ndcg@{k}"] = dcg / idcg if idcg else 0.0
        gold_sources = {g["source"] for g in gold}
        got_sources = {c["metadata"].get("source") for c in top}
        out[f"paper_coverage@{k}"] = len(gold_sources & got_sources) / len(gold_sources)
    out[f"mrr@{PRIMARY_K}"] = 1.0 / (first_rel + 1) if first_rel is not None and first_rel < PRIMARY_K else 0.0
    return out


def primary_retrieval_score(agg: Dict[str, float]) -> float:
    """Single number used to pick winners in the greedy sweep."""
    return 0.5 * agg[f"recall@{PRIMARY_K}"] + 0.5 * agg[f"mrr@{PRIMARY_K}"]


# ------------------------------------------------------------ judge prompts
def _contexts_block(chunks: List[Dict[str, Any]], max_chars: int = 1200) -> str:
    parts = []
    for i, c in enumerate(chunks, 1):
        parts.append(f"[{i}] {c['content'][:max_chars]}")
    return "\n\n".join(parts) if parts else "(no passages)"


FAITHFULNESS_PROMPT = """You are a strict fact-checking judge.

PASSAGES:
{contexts}

ANSWER TO CHECK:
{answer}

Task: Break the ANSWER into its distinct factual claims (at most 10; ignore greetings, hedges, \
and statements that the information was not found). For each claim decide whether it is directly \
supported by the PASSAGES (true) or not supported / contradicted / only general knowledge (false).

Return JSON: {{"claims": [{{"claim": "<short claim>", "supported": true}}]}}
If the answer makes no factual claims, return {{"claims": []}}."""

ANSWER_QUALITY_PROMPT = """You are an expert grader for a research-paper question answering system.

QUESTION: {question}

REFERENCE ANSWER (ground truth written from the paper): {reference}

SYSTEM ANSWER: {answer}

Grade the SYSTEM ANSWER:
- "relevance" (1-5): does it directly address the question asked? 5 = fully on-topic and focused.
- "correctness" (1-5): agreement with the REFERENCE ANSWER. 5 = all key facts match, 3 = partially \
correct or missing key facts, 1 = wrong or contradicts the reference. If the reference says the \
information is not available, give 5 when the system also says it cannot find it and 1 when it \
invents an answer.
- "refused" (true/false): does the SYSTEM ANSWER say it could not find / does not have the information \
in the papers instead of answering?

Return JSON: {{"relevance": <1-5>, "correctness": <1-5>, "refused": <true|false>, "reason": "<one sentence>"}}"""

CONTEXT_PROMPT = """You are judging the quality of retrieved passages for a question.

QUESTION: {question}
REFERENCE ANSWER: {reference}

PASSAGES:
{contexts}

Return JSON with:
- "relevant": a list of booleans, one per passage in order, true if the passage contains information \
useful for answering the QUESTION.
- "reference_statements": split the REFERENCE ANSWER into its key statements (max 6) and for each say \
whether it can be found in (attributed to) at least one passage.

Format: {{"relevant": [true, false], "reference_statements": [{{"statement": "...", "attributed": true}}]}}"""


def _clamp_score(v: Any) -> Optional[float]:
    try:
        return max(1.0, min(5.0, float(v)))
    except (TypeError, ValueError):
        return None


def judge_faithfulness(judge, answer: str, chunks) -> Dict[str, Any]:
    out = judge.json(FAITHFULNESS_PROMPT.format(contexts=_contexts_block(chunks), answer=answer[:4000]))
    claims = [c for c in out.get("claims", []) if isinstance(c, dict)]
    if not claims:
        return {"faithfulness": None, "n_claims": 0, "claims": []}
    supported = sum(bool(c.get("supported")) for c in claims)
    return {"faithfulness": supported / len(claims), "n_claims": len(claims), "claims": claims}


def judge_answer_quality(judge, question: str, reference: str, answer: str) -> Dict[str, Any]:
    out = judge.json(ANSWER_QUALITY_PROMPT.format(question=question, reference=reference, answer=answer[:4000]))
    rel, cor = _clamp_score(out.get("relevance")), _clamp_score(out.get("correctness"))
    return {
        "answer_relevance": (rel - 1) / 4 if rel is not None else None,
        "answer_correctness": (cor - 1) / 4 if cor is not None else None,
        "refused": bool(out.get("refused")),
        "judge_reason": out.get("reason", ""),
    }


def judge_context(judge, question: str, reference: str, chunks) -> Dict[str, Any]:
    out = judge.json(CONTEXT_PROMPT.format(question=question, reference=reference, contexts=_contexts_block(chunks)))
    rel = [bool(x) for x in out.get("relevant", [])][: len(chunks)]
    # RAGAS-style context precision: mean precision@i over relevant positions
    precision = None
    if rel and any(rel):
        hits, acc = 0, 0.0
        for i, r in enumerate(rel, 1):
            if r:
                hits += 1
                acc += hits / i
        precision = acc / hits
    elif rel:
        precision = 0.0
    stmts = [s for s in out.get("reference_statements", []) if isinstance(s, dict)]
    recall = sum(bool(s.get("attributed")) for s in stmts) / len(stmts) if stmts else None
    return {"context_precision": precision, "context_recall": recall}


# ---------------------------------------------------------- citation checks
_BRACKET = re.compile(r"\[(\d+(?:\s*[,;\-–]\s*\d+)*)\]")
_PASSAGE = re.compile(r"passage\s+(\d+)", re.IGNORECASE)
_PDF = re.compile(r"([\w\-.]+\.pdf)", re.IGNORECASE)
_PAGE = re.compile(r"\bpages?\s*(\d+)", re.IGNORECASE)


def citation_metrics(answer: str, chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Checks that every citation in the answer points at something actually retrieved."""
    n = len(chunks)
    sources = {c["metadata"].get("source", "").lower() for c in chunks}
    pages = {int(c["metadata"].get("page", -1)) for c in chunks}
    total = valid = 0
    for m in _BRACKET.finditer(answer):
        for num in re.findall(r"\d+", m.group(1)):
            total += 1
            valid += 1 <= int(num) <= n
    for m in _PASSAGE.finditer(answer):
        total += 1
        valid += 1 <= int(m.group(1)) <= n
    for m in _PDF.finditer(answer):
        total += 1
        valid += m.group(1).lower() in sources
    for m in _PAGE.finditer(answer):
        total += 1
        valid += int(m.group(1)) in pages
    return {"has_citation": float(total > 0), "citation_accuracy": valid / total if total else None}
