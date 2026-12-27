"""Configurable retrieval: dense / MMR / hybrid BM25 + RRF / rerank / query transforms."""
import math
import re
import threading
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from langchain_chroma import Chroma

from rag.settings import RAGSettings, app_settings
from rag.vectorstore import get_vectorstore

RRF_K = 60
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = set(
    "a an the of to in on for and or is are was were be by with as at from that this which what how why "
    "does do did it its into than then their there these those paper papers".split()
)

LLMCall = Callable[[str], str]


@dataclass(frozen=True)
class Scope:
    """Which passages a search may see. Applied to the vector search and to BM25 alike."""

    owner_id: str
    paper_ids: Tuple[str, ...]

    def where(self) -> Dict[str, Any]:
        return {"$and": [{"owner_id": self.owner_id}, {"paper_id": {"$in": list(self.paper_ids)}}]}

    def allows(self, meta: Dict[str, Any]) -> bool:
        return meta.get("owner_id") == self.owner_id and meta.get("paper_id") in self.paper_ids


def _tokenize(text: str) -> List[str]:
    text = unicodedata.normalize("NFKC", text)  # PDFs spell the "fi" in "fine-tuning" as one character
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


# ---------------------------------------------------------------- corpus cache
class _Corpus:
    def __init__(self, collection):
        data = collection.get(include=["documents", "metadatas"])
        self.count = collection.count()
        self.ids: List[str] = data["ids"]
        self.docs: List[str] = data["documents"]
        self.metas: List[Dict[str, Any]] = data["metadatas"]
        self.index = {cid: i for i, cid in enumerate(self.ids)}
        self._bm25 = None
        self.paper_aliases = _build_aliases(self.metas)

    @property
    def bm25(self):
        if self._bm25 is None:
            from rank_bm25 import BM25Okapi

            self._bm25 = BM25Okapi([_tokenize(d) for d in self.docs] or [[""]])
        return self._bm25


_CORPORA: Dict[str, _Corpus] = {}


def _corpus_for(vectorstore: Chroma) -> _Corpus:
    col = vectorstore._collection
    key = f"{id(col._client)}::{col.name}"
    cached = _CORPORA.get(key)
    if cached is None or cached.count != col.count():
        cached = _CORPORA[key] = _Corpus(col)
    return cached


def invalidate_caches() -> None:
    _CORPORA.clear()
    _default_retriever.cache_clear()


# ------------------------------------------------------------ paper detection
def _acronym(title: str) -> str:
    words = []
    for w in re.split(r"[\s\-]+", title):
        if w[:1].isupper():
            words.append(w[0])
        else:
            break
    return "".join(words) if len(words) >= 2 else ""


def _build_aliases(metas: Sequence[Dict[str, Any]]) -> List[Tuple[str, str]]:
    """(alias, source) pairs, longest first, used to spot papers named in a query."""
    aliases = set()
    for meta in metas:
        source = meta.get("source", "")
        title = meta.get("title", "") or ""
        stem = re.split(r"[_\s.]", source)[0]
        if len(stem) >= 3:
            aliases.add((stem, source))
        if ":" in title:
            head = title.split(":")[0].strip()
            if 2 <= len(head) <= 30:
                aliases.add((head, source))
        acr = _acronym(title)
        if len(acr) >= 3:
            aliases.add((acr, source))
        if len(title) > 10:
            aliases.add((title, source))
    return sorted(aliases, key=lambda a: -len(a[0]))


def papers_named_in(query: str, aliases: List[Tuple[str, str]]) -> List[str]:
    found: List[str] = []
    work = query
    for alias, source in aliases:
        m = re.search(rf"(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])", work, re.IGNORECASE)
        if m:
            if source not in found:
                found.append(source)
            work = work[: m.start()] + " " * len(m.group(0)) + work[m.end() :]
    return found


# ------------------------------------------------------------------ reranker
_LOAD_LOCK = threading.Lock()


def _cross_encoder(model_name: str):
    """The reranker, loaded once. A question asked while the warm-up is still loading it waits for
    that copy: loading a second one at the same time took 1.1 GB more memory and slowed both down."""
    with _LOAD_LOCK:
        return _load_cross_encoder(model_name)


@lru_cache(maxsize=2)
def _load_cross_encoder(model_name: str):
    from sentence_transformers import CrossEncoder

    try:  # use the local copy if already downloaded (avoids Hub round-trips on every start)
        return CrossEncoder(model_name, max_length=512, local_files_only=True)
    except Exception:
        return CrossEncoder(model_name, max_length=512)


_RERANK_LOCK = threading.Lock()  # one rerank at a time: they compete for the same CPU cores


def _default_llm_call() -> LLMCall:
    from utils.llm import get_llm

    llm = get_llm(temperature=0)
    return lambda prompt: llm.invoke(prompt).content


MULTI_QUERY_PROMPT = """You help search a library of academic research papers.
Rewrite the question below into 3 different search queries that use different wording and \
terminology (synonyms, technical terms, expanded acronyms) but keep the same meaning.
Return ONLY the 3 queries, one per line, no numbering, no extra text.

Question: {query}"""

HYDE_PROMPT = """Write a short passage (3-5 sentences) in the style of an academic research paper \
that would directly answer the question below. Use precise technical language. \
Return only the passage.

Question: {query}"""


# ----------------------------------------------------------------- retriever
class Retriever:
    def __init__(self, settings: RAGSettings, vectorstore: Chroma, llm_call: Optional[LLMCall] = None,
                 scope: Optional[Scope] = None):
        self.s = settings
        self.scope = scope
        self.vs = vectorstore
        self.emb = vectorstore.embeddings
        self._llm_call = llm_call

    @property
    def llm_call(self) -> LLMCall:
        if self._llm_call is None:
            self._llm_call = _default_llm_call()
        return self._llm_call

    # -- primitive searches -------------------------------------------------
    def _dense(self, vec: List[float], n: int, where: Optional[dict] = None, with_emb: bool = False):
        corpus = _corpus_for(self.vs)
        if corpus.count == 0:
            return []
        if self.scope:
            where = {"$and": [self.scope.where(), where]} if where else self.scope.where()
        include = ["distances"] + (["embeddings"] if with_emb else [])
        res = self.vs._collection.query(
            query_embeddings=[vec], n_results=min(n, corpus.count), where=where, include=include
        )
        ids, dists = res["ids"][0], res["distances"][0]
        embs = res["embeddings"][0] if with_emb else [None] * len(ids)
        return [(cid, 1.0 - d, e) for cid, d, e in zip(ids, dists, embs)]

    def _bm25(self, query: str, n: int) -> List[Tuple[str, float]]:
        corpus = _corpus_for(self.vs)
        if corpus.count == 0:
            return []
        scores = corpus.bm25.get_scores(_tokenize(query))
        if self.scope:
            scores = np.where([self.scope.allows(m) for m in corpus.metas], scores, 0.0)
        top = np.argsort(-scores)[:n]
        return [(corpus.ids[i], float(scores[i])) for i in top if scores[i] > 0]

    @staticmethod
    def _mmr(query_vec, cands, k: int, lam: float) -> List[Tuple[str, float]]:
        if not cands:
            return []
        q = np.asarray(query_vec, dtype=float)
        E = np.asarray([c[2] for c in cands], dtype=float)
        E = E / (np.linalg.norm(E, axis=1, keepdims=True) + 1e-12)
        q = q / (np.linalg.norm(q) + 1e-12)
        rel = E @ q
        selected: List[int] = []
        remaining = list(range(len(cands)))
        while remaining and len(selected) < k:
            if selected:
                div = (E[remaining] @ E[selected].T).max(axis=1)
            else:
                div = np.zeros(len(remaining))
            mmr = lam * rel[remaining] - (1 - lam) * div
            best = remaining[int(np.argmax(mmr))]
            selected.append(best)
            remaining.remove(best)
        return [(cands[i][0], float(cands[i][1])) for i in selected]

    @staticmethod
    def _rrf(rankings: List[List[str]]) -> List[Tuple[str, float]]:
        scores: Dict[str, float] = defaultdict(float)
        for ranking in rankings:
            for rank, cid in enumerate(ranking):
                scores[cid] += 1.0 / (RRF_K + rank + 1)
        return sorted(scores.items(), key=lambda x: -x[1])

    # -- query transforms ---------------------------------------------------
    def _query_variants(self, query: str) -> Tuple[List[str], Optional[str]]:
        """Returns (queries to embed as queries, optional hypothetical document)."""
        if self.s.query_transform == "multi_query":
            try:
                out = self.llm_call(MULTI_QUERY_PROMPT.format(query=query))
                extra = [re.sub(r"^[\s\-\*\d\.\)]+", "", l).strip() for l in out.splitlines()]
                extra = [q for q in extra if len(q) > 5][:3]
            except Exception:
                extra = []
            return [query] + extra, None
        if self.s.query_transform == "hyde":
            try:
                return [query], self.llm_call(HYDE_PROMPT.format(query=query)).strip()
            except Exception:
                return [query], None
        return [query], None

    # -- pipeline -------------------------------------------------------------
    def candidates(self, query: str, pool: int) -> List[Tuple[str, float]]:
        s = self.s
        queries, hypo = self._query_variants(query)
        vectors = [self.emb.embed_query(q) for q in queries]
        if hypo:
            vectors.append(self.emb.embed_documents([hypo])[0])

        n = max(pool, s.fetch_k)
        single_dense = len(vectors) == 1 and not s.hybrid
        if single_dense:
            cands = self._dense(vectors[0], n, with_emb=(s.search_type == "mmr" and not s.rerank))
            if s.search_type == "mmr" and not s.rerank:
                return self._mmr(vectors[0], cands, pool, s.mmr_lambda)
            return [(c[0], c[1]) for c in cands[:pool]]

        rankings = [[c[0] for c in self._dense(v, n)] for v in vectors]
        if s.hybrid:
            rankings += [[cid for cid, _ in self._bm25(q, n)] for q in queries]
        return self._rrf(rankings)[:pool]

    def _rerank(self, query: str, cands: List[Tuple[str, float]], k: int) -> List[Tuple[str, float]]:
        corpus = _corpus_for(self.vs)
        if not cands:
            return []
        cands = [c for c in cands if c[0] in corpus.index]  # a paper may be deleted mid-search
        texts = [corpus.docs[corpus.index[cid]] for cid, _ in cands]
        if not texts:
            return []
        with _RERANK_LOCK:
            model = _cross_encoder(self.s.rerank_model)
            logits = model.predict([(query, t) for t in texts], batch_size=16, show_progress_bar=False)
        # CrossEncoder already applies a sigmoid for single-label models, so these are relevance
        # probabilities in [0, 1]; only squash when the model returns raw logits.
        vals = [float(l) for l in logits]
        if any(v < 0.0 or v > 1.0 for v in vals):
            vals = [1.0 / (1.0 + math.exp(-v)) for v in vals]
        scored = [(cid, v) for (cid, _), v in zip(cands, vals)]
        return sorted(scored, key=lambda x: -x[1])[:k]

    def _ensure_paper_coverage(self, query: str, ranked: List[Tuple[str, float]], k: int, per_paper: int = 2):
        corpus = _corpus_for(self.vs)
        named = papers_named_in(query, corpus.paper_aliases)
        if not named:
            return ranked[:k]
        src = lambda cid: corpus.metas[corpus.index[cid]].get("source")
        chosen = list(ranked[:k])
        qvec = self.emb.embed_query(query)
        for source in named:
            have = [c for c in chosen if src(c[0]) == source]
            if len(have) >= per_paper:
                continue
            ids_in = {c[0] for c in chosen}
            extra = [(cid, sc) for cid, sc, _ in self._dense(qvec, per_paper + len(have), where={"source": source})
                     if cid not in ids_in][: per_paper - len(have)]
            chosen.extend(extra)
        # Trim back to k: drop lowest-ranked chunks from papers that are not named
        # first, then from named papers that exceed their quota.
        while len(chosen) > k:
            counts = defaultdict(int)
            for cid, _ in chosen:
                counts[src(cid)] += 1
            for idx in range(len(chosen) - 1, -1, -1):
                s_ = src(chosen[idx][0])
                if s_ not in named:
                    break
            else:
                idx = next(
                    (i for i in range(len(chosen) - 1, -1, -1) if counts[src(chosen[i][0])] > per_paper),
                    len(chosen) - 1,
                )
            chosen.pop(idx)
        return chosen

    def retrieve(self, query: str, top_k: Optional[int] = None) -> List[Dict[str, Any]]:
        k = top_k or self.s.top_k
        pool = self.s.rerank_fetch if self.s.rerank else k
        ranked = self.candidates(query, pool)
        if self.s.rerank:
            ranked = self._rerank(query, ranked, k)
        if self.s.paper_aware:
            ranked = self._ensure_paper_coverage(query, ranked, k)
        ranked = ranked[:k]

        corpus = _corpus_for(self.vs)
        results = []
        for cid, score in ranked:
            i = corpus.index.get(cid)
            if i is None:
                continue
            meta = corpus.metas[i] or {}
            if self.scope and not self.scope.allows(meta):
                continue
            results.append(
                {
                    "content": corpus.docs[i],
                    "metadata": {
                        "source": meta.get("source", "Unknown"),
                        "page": meta.get("page", 0),
                        "chunk_id": meta.get("chunk_id", cid),
                        "title": meta.get("title", ""),
                        "section": meta.get("section", ""),
                        "score": round(float(score), 4),
                        **({"paper_id": meta["paper_id"]} if "paper_id" in meta else {}),
                    },
                }
            )
        return results


@lru_cache(maxsize=1)
def _default_retriever() -> Retriever:
    settings = app_settings()
    return Retriever(settings, get_vectorstore(settings))


def retrieve_documents(query: str, top_k: Optional[int] = None) -> Dict[str, Any]:
    """Retrieve relevant chunks for the live app using the configured strategy."""
    try:
        chunks = _default_retriever().retrieve(query, top_k)
        return {"query": query, "chunks": chunks, "sources": [c["metadata"] for c in chunks]}
    except Exception as e:
        print(f"Error retrieving documents: {e}")
        return {"query": query, "chunks": [], "sources": []}
