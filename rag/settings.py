"""Single source of truth for every tunable RAG knob.

The live app builds a ``RAGSettings`` from ``utils/config.py``; the evaluation
harness (``eval/``) builds variants of it for experiments. Both run the exact
same ingestion and retrieval code, so benchmark numbers reflect what ships.
"""
import hashlib
import json
from dataclasses import dataclass, asdict, replace, fields
from typing import Literal

SearchType = Literal["similarity", "mmr"]
QueryTransform = Literal["none", "multi_query", "hyde"]

# Fields that change what gets written to the vector store. Changing any of
# them requires a re-index (and therefore a separate Chroma collection).
INGEST_FIELDS = (
    "chunk_size",
    "chunk_overlap",
    "clean_text",
    "embedding_model",
    "embed_prefixes",
    "contextual_headers",
)


@dataclass(frozen=True)
class RAGSettings:
    # --- ingestion ---
    chunk_size: int = 1000
    chunk_overlap: int = 150
    clean_text: bool = False          # block-aware extraction, de-hyphenation, drop refs/headers
    embedding_model: str = "nomic-embed-text"
    embed_prefixes: bool = False      # model-specific query/document task prefixes
    contextual_headers: bool = False  # prepend "Paper: <title> | Section: <heading>" to chunks
    # --- retrieval ---
    search_type: SearchType = "mmr"   # only used when hybrid=False and rerank=False
    mmr_lambda: float = 0.5
    top_k: int = 8
    fetch_k: int = 20                 # candidate pool for MMR / hybrid fusion
    hybrid: bool = False              # BM25 + dense fused with Reciprocal Rank Fusion
    rerank: bool = False              # cross-encoder rerank of the candidate pool
    rerank_model: str = "BAAI/bge-reranker-base"
    rerank_fetch: int = 30
    query_transform: QueryTransform = "none"
    paper_aware: bool = False         # guarantee coverage of papers named in the query
    # --- generation ---
    prompt_style: Literal["baseline", "cited"] = "baseline"

    def with_(self, **changes) -> "RAGSettings":
        return replace(self, **changes)

    def ingest_key(self) -> str:
        payload = {k: getattr(self, k) for k in INGEST_FIELDS}
        return hashlib.sha1(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:10]

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "RAGSettings":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})


def app_settings() -> RAGSettings:
    """Settings used by the live Streamlit app (read from utils/config.py)."""
    from utils import config as c

    return RAGSettings(
        chunk_size=c.CHUNK_SIZE,
        chunk_overlap=c.CHUNK_OVERLAP,
        clean_text=c.CLEAN_TEXT,
        embedding_model=c.EMBEDDING_MODEL,
        embed_prefixes=c.EMBED_PREFIXES,
        contextual_headers=c.CONTEXTUAL_HEADERS,
        search_type=c.SEARCH_TYPE,
        mmr_lambda=c.MMR_LAMBDA,
        top_k=c.TOP_K,
        fetch_k=c.FETCH_K,
        hybrid=c.USE_HYBRID,
        rerank=c.USE_RERANKER,
        rerank_model=c.RERANK_MODEL,
        rerank_fetch=c.RERANK_FETCH,
        query_transform=c.QUERY_TRANSFORM,
        paper_aware=c.PAPER_AWARE,
        prompt_style=c.PROMPT_STYLE,
    )
