"""Generate the frozen evaluation test set with the judge LLM.

    python -m eval.build_testset            # build eval/testset.json
    python -m eval.build_testset --review   # print a sample for manual spot-checking

Gold evidence is stored as (paper, page, verbatim evidence quote), not chunk ids,
so the same test set is valid for every chunking strategy.
"""
import argparse
import json
import random
import re
from datetime import date
from itertools import combinations
from typing import Any, Dict, List, Optional

import numpy as np

from eval import JUDGE_MODEL, PAPERS_DIR, TESTSET_PATH
from eval.llm import CachedLLM
from eval.metrics import evidence_coverage, normalize
from eval.pipeline import paper_files
from rag.embeddings import get_embedding_function
from rag.ingest import build_chunks
from rag.settings import RAGSettings

TARGETS = {"factual": 35, "conceptual": 20, "comparison": 15, "unanswerable": 10}
OVERSAMPLE = 1.3
SEED = 13

FACTUAL_PROMPT = """You are writing exam questions to test a search assistant over a library of \
research papers. Below is a passage from the paper "{title}".

PASSAGE:
{passage}

Write ONE specific question that can be answered from this passage alone (a fact, number, design \
choice, definition or result).
Rules:
- The question must make sense on its own to someone who has not seen the passage. Mention the paper \
by its common short name (e.g. "{short}") when needed, because the library contains several papers.
- Paraphrase: do NOT copy more than 4 consecutive words from the passage into the question.
- "evidence" must be ONE sentence copied EXACTLY (verbatim) from the passage that contains the answer.
- "answer" is a concise, complete answer (1-3 sentences).

Return JSON: {{"question": "...", "answer": "...", "evidence": "..."}}"""

CONCEPTUAL_PROMPT = """You are writing exam questions to test a search assistant over a library of \
research papers. Below are two consecutive passages from the paper "{title}".

PASSAGE A:
{a}

PASSAGE B:
{b}

Write ONE question about how or why something works that needs information from BOTH passages to be \
answered well (e.g. explain a mechanism and its motivation, or a method and its result).
Rules:
- Self-contained; mention the paper by its short name (e.g. "{short}").
- Paraphrase: do NOT copy more than 4 consecutive words from the passages.
- "evidence_a" / "evidence_b": ONE sentence copied EXACTLY from passage A / passage B that supports the answer.
- "answer": 2-4 sentences combining both passages.

Return JSON: {{"question": "...", "answer": "...", "evidence_a": "...", "evidence_b": "..."}}"""

COMPARISON_PROMPT = """You are writing exam questions to test a search assistant over a library of \
research papers. Below is a passage from paper X ("{title_a}") and a passage from paper Y ("{title_b}").

PASSAGE FROM X:
{a}

PASSAGE FROM Y:
{b}

Write ONE question that asks to COMPARE or CONTRAST the two papers on a specific aspect that both \
passages discuss. The question must name both papers by their short names ("{short_a}" and "{short_b}").
Rules:
- Paraphrase: do NOT copy more than 4 consecutive words from the passages.
- "evidence_a" / "evidence_b": ONE sentence copied EXACTLY from each passage supporting the answer.
- "answer": 2-4 sentences covering both papers.

Return JSON: {{"question": "...", "answer": "...", "evidence_a": "...", "evidence_b": "..."}}"""

UNANSWERABLE_PROMPT = """A search assistant answers questions using ONLY this library of research papers:
{titles}

Write {n} realistic questions a researcher might ask this assistant that CANNOT be answered from these \
papers, because the information is not in them. Mix these kinds:
- details about other, real models or papers not in the library (e.g. GPT-4, Mamba, T5 training data)
- experiments or datasets these papers never ran (be specific and plausible)
- events after the papers were published
Do not ask anything that the listed papers would plausibly cover.

Return JSON: {{"questions": ["...", "..."]}}"""

VERIFY_UNANSWERABLE_PROMPT = """QUESTION: {question}

PASSAGES (from the only papers available):
{passages}

Does any passage contain a sentence that actually ANSWERS the question (not just mentions the same topic)?
If yes, copy that sentence EXACTLY. If no passage answers it, return an empty quote.

Return JSON: {{"quote": "<exact sentence or empty string>"}}"""


def short_name(filename: str) -> str:
    return re.split(r"[_.]", filename)[0]


def good_passage(text: str) -> bool:
    body = text.split("\n", 1)[-1]
    if len(body) < 500:
        return False
    letters = sum(ch.isalpha() for ch in body)
    words = body.split()
    long_words = sum(len(w) > 3 for w in words)
    return letters / len(body) > 0.7 and long_words / max(len(words), 1) > 0.35


def copies_passage(question: str, passage: str) -> bool:
    return evidence_coverage(question, passage) > 0.6


def verified_evidence(evidence: Optional[str], passage: str) -> Optional[str]:
    if evidence and len(normalize(evidence)) > 20 and evidence_coverage(evidence, passage) >= 0.8:
        return evidence.strip()
    return None


def jaccard(a: str, b: str) -> float:
    sa, sb = set(normalize(a).split()), set(normalize(b).split())
    return len(sa & sb) / max(len(sa | sb), 1)


def load_corpus() -> Dict[str, List]:
    canonical = RAGSettings(clean_text=True, chunk_size=1200, chunk_overlap=0)
    corpus = {}
    for f in paper_files():
        chunks = [c for c in build_chunks(f.read_bytes(), f.name, canonical)]
        corpus[f.name] = chunks
    return corpus


def gold(chunk, evidence) -> Dict[str, Any]:
    return {"source": chunk.metadata["source"], "page": chunk.metadata["page"],
            "evidence": verified_evidence(evidence, chunk.page_content)}


def build(judge: CachedLLM) -> List[Dict[str, Any]]:
    rng = random.Random(SEED)
    corpus = load_corpus()
    papers = sorted(corpus)
    titles = {p: corpus[p][0].metadata["title"] for p in papers}
    good = {p: [c for c in corpus[p] if good_passage(c.page_content)] for p in papers}
    items: List[Dict[str, Any]] = []

    def n_for(kind):
        return int(round(TARGETS[kind] * OVERSAMPLE))

    # ---- factual: single passage, spread evenly over papers
    pool = []
    per_paper = -(-n_for("factual") // len(papers))
    for p in papers:
        pool += rng.sample(good[p], min(per_paper, len(good[p])))
    for c in pool[: n_for("factual")]:
        src = c.metadata["source"]
        try:
            out = judge.json(FACTUAL_PROMPT.format(title=titles[src], short=short_name(src), passage=c.page_content))
        except ValueError:
            continue
        q = out.get("question", "").strip()
        if len(q) < 15 or copies_passage(q, c.page_content):
            continue
        items.append({"type": "factual", "question": q, "reference_answer": out.get("answer", "").strip(),
                      "gold": [gold(c, out.get("evidence"))]})
        print(f"  factual {sum(i['type'] == 'factual' for i in items)}: {q[:90]}")

    # ---- conceptual: two consecutive passages from the same paper
    pairs = []
    for p in papers:
        chunks = good[p]
        for a, b in zip(chunks, chunks[1:]):
            if abs(a.metadata["page"] - b.metadata["page"]) <= 1 and a.metadata["section"] == b.metadata["section"]:
                pairs.append((a, b))
    rng.shuffle(pairs)
    by_paper: Dict[str, List] = {}
    for a, b in pairs:
        by_paper.setdefault(a.metadata["source"], []).append((a, b))
    chosen = []
    while len(chosen) < n_for("conceptual") and any(by_paper.values()):
        for p in papers:
            if by_paper.get(p) and len(chosen) < n_for("conceptual"):
                chosen.append(by_paper[p].pop())
    for a, b in chosen:
        src = a.metadata["source"]
        try:
            out = judge.json(CONCEPTUAL_PROMPT.format(title=titles[src], short=short_name(src),
                                                      a=a.page_content, b=b.page_content))
        except ValueError:
            continue
        q = out.get("question", "").strip()
        if len(q) < 15 or copies_passage(q, a.page_content + " " + b.page_content):
            continue
        g = [gold(a, out.get("evidence_a")), gold(b, out.get("evidence_b"))]
        if g[0]["page"] == g[1]["page"] and not (g[0]["evidence"] and g[1]["evidence"]):
            g = [g[0] if g[0]["evidence"] else g[1]]
        items.append({"type": "conceptual", "question": q, "reference_answer": out.get("answer", "").strip(), "gold": g})
        print(f"  conceptual {sum(i['type'] == 'conceptual' for i in items)}: {q[:90]}")

    # ---- comparison: most similar passage pair across two papers
    emb = get_embedding_function("nomic-embed-text", True)
    paper_pairs = list(combinations(papers, 2))
    rng.shuffle(paper_pairs)
    for pa, pb in paper_pairs[: n_for("comparison")]:
        ca = rng.sample(good[pa], min(12, len(good[pa])))
        cb = rng.sample(good[pb], min(12, len(good[pb])))
        ea = np.array(emb.embed_documents([c.page_content for c in ca]))
        eb = np.array(emb.embed_documents([c.page_content for c in cb]))
        sim = (ea / np.linalg.norm(ea, axis=1, keepdims=True)) @ (eb / np.linalg.norm(eb, axis=1, keepdims=True)).T
        i, j = np.unravel_index(np.argmax(sim), sim.shape)
        a, b = ca[i], cb[j]
        try:
            out = judge.json(COMPARISON_PROMPT.format(title_a=titles[pa], title_b=titles[pb], short_a=short_name(pa),
                                                      short_b=short_name(pb), a=a.page_content, b=b.page_content))
        except ValueError:
            continue
        q = out.get("question", "").strip()
        if len(q) < 15:
            continue
        items.append({"type": "comparison", "question": q, "reference_answer": out.get("answer", "").strip(),
                      "gold": [gold(a, out.get("evidence_a")), gold(b, out.get("evidence_b"))]})
        print(f"  comparison {sum(i['type'] == 'comparison' for i in items)}: {q[:90]}")

    # ---- unanswerable: generated, then verified against the nearest passages
    all_chunks = [c for p in papers for c in corpus[p]]
    all_emb = np.array(emb.embed_documents([c.page_content for c in all_chunks]))
    all_emb /= np.linalg.norm(all_emb, axis=1, keepdims=True)
    title_list = "\n".join(f"- {titles[p]}" for p in papers)
    out = judge.json(UNANSWERABLE_PROMPT.format(titles=title_list, n=n_for("unanswerable") + 4))
    for q in [q for q in out.get("questions", []) if isinstance(q, str)]:
        qv = np.array(emb.embed_query(q))
        top = np.argsort(-(all_emb @ (qv / np.linalg.norm(qv))))[:6]
        passages = "\n\n".join(f"[{k + 1}] {all_chunks[t].page_content[:1000]}" for k, t in enumerate(top))
        verdict = judge.json(VERIFY_UNANSWERABLE_PROMPT.format(question=q, passages=passages))
        quote = (verdict.get("quote") or "").strip()
        context = " ".join(all_chunks[t].page_content for t in top)
        # answerable only if the judge can point at a real sentence in the passages
        if len(quote) < 20 or evidence_coverage(quote, context) < 0.8:
            items.append({"type": "unanswerable", "question": q.strip(),
                          "reference_answer": "The uploaded papers do not contain this information.", "gold": []})
            print(f"  unanswerable {sum(i['type'] == 'unanswerable' for i in items)}: {q[:90]}")

    # ---- dedupe and trim to targets
    final: List[Dict[str, Any]] = []
    for it in items:
        if any(jaccard(it["question"], f["question"]) > 0.6 for f in final):
            continue
        if sum(f["type"] == it["type"] for f in final) < TARGETS[it["type"]]:
            final.append(it)
    for n, it in enumerate(final, 1):
        it["id"] = f"q{n:03d}"
    return [{"id": it["id"], **{k: v for k, v in it.items() if k != "id"}} for it in final]


def disambiguate(items: List[Dict[str, Any]]) -> int:
    """Make every answerable question name its source paper(s).

    The library holds several papers, so "What does the paper propose?" is
    ambiguous. Deterministic rewrite, no LLM involved."""
    from rag.retriever import _build_aliases, papers_named_in
    from rag.text_processing import load_pdf_pages

    metas = []
    for f in paper_files():
        title, _ = load_pdf_pages(f.read_bytes(), f.name, clean=True)
        metas.append({"source": f.name, "title": title})
    aliases = _build_aliases(metas)
    changed = 0
    for it in items:
        if it["type"] == "unanswerable":
            continue
        q = it["question"]
        named = set(papers_named_in(q, aliases))
        for src in dict.fromkeys(g["source"] for g in it["gold"]):
            if src in named:
                continue
            short = short_name(src)
            new, n = re.subn(r"\b[Tt]he (paper|study|work|authors?|proposed (?:method|model|approach))\b",
                             lambda m: f"the {short} {m.group(1)}", q, count=1)
            if not n:
                new = f"In the {short} paper, " + (q[0].lower() + q[1:] if q[1:2].islower() else q)
            q = new
            named.add(src)
            changed += 1
        it.setdefault("original_question", it["question"]) if q != it["question"] else None
        it["question"] = q
    return changed


def review(n: int = 12) -> None:
    data = json.loads(TESTSET_PATH.read_text(encoding="utf-8"))
    items = data["items"]
    from collections import Counter
    print("Counts:", dict(Counter(i["type"] for i in items)))
    ev = sum(1 for i in items for g in i["gold"] if g["evidence"])
    tot = sum(len(i["gold"]) for i in items)
    print(f"Gold items with verified evidence quote: {ev}/{tot}")
    for it in random.Random(1).sample(items, min(n, len(items))):
        print(f"\n[{it['id']} | {it['type']}] {it['question']}")
        print(f"   A: {it['reference_answer'][:300]}")
        for g in it["gold"]:
            print(f"   gold: {g['source']} p{g['page']} | {(g['evidence'] or '(page-level)')[:120]}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--review", action="store_true")
    ap.add_argument("--postprocess", action="store_true", help="name source papers in ambiguous questions")
    args = ap.parse_args()
    if args.review:
        return review()
    if args.postprocess:
        data = json.loads(TESTSET_PATH.read_text(encoding="utf-8"))
        n = disambiguate(data["items"])
        TESTSET_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Disambiguated {n} question/paper references")
        return review()
    judge = CachedLLM(JUDGE_MODEL, json_mode=True, temperature=0.0)
    items = build(judge)
    disambiguate(items)
    manifest = json.loads((PAPERS_DIR / "manifest.json").read_text()) if (PAPERS_DIR / "manifest.json").exists() else []
    TESTSET_PATH.write_text(json.dumps({
        "created": str(date.today()), "generator": JUDGE_MODEL, "seed": SEED, "corpus": manifest, "items": items,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nWrote {len(items)} questions -> {TESTSET_PATH}")
    review()


if __name__ == "__main__":
    main()
