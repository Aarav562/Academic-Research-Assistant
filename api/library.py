"""The vector index as seen by one owner.

Each owner has a Chroma collection of their own, which also keeps BM25 word statistics separate,
and every search is filtered by owner and paper on top of that.
"""
import uuid
from dataclasses import replace
from functools import lru_cache
from typing import Any, Dict, List, Sequence

from langchain_chroma import Chroma

from rag.ingest import build_chunks, index_chunks
from rag.retriever import Retriever, Scope, _cross_encoder, invalidate_caches
from rag.settings import app_settings
from rag import vectorstore
from rag.vectorstore import collection_name_for, get_vectorstore
from utils import config


def index_key() -> str:
    """Fingerprint of the ingestion settings. Papers indexed under another one need re-indexing."""
    return app_settings().ingest_key()


@lru_cache(maxsize=256)
def _store(owner_id: uuid.UUID) -> Chroma:
    settings = app_settings()
    return get_vectorstore(settings, collection_name=f"{collection_name_for(settings, 'ara_user')}_{owner_id.hex}")


def index_pdf(data: bytes, filename: str, owner_id: uuid.UUID, paper_id: uuid.UUID) -> List[Any]:
    """Index a paper, replacing whatever was indexed for it before. Returns its chunks."""
    chunks = build_chunks(data, filename, app_settings(), paper_id=str(paper_id), owner_id=str(owner_id))
    if chunks:
        index_chunks(chunks, _store(owner_id), paper_key="paper_id")
        invalidate_caches()
    return chunks


def remove_paper(owner_id: uuid.UUID, paper_id: uuid.UUID) -> None:
    _store(owner_id)._collection.delete(where={"paper_id": str(paper_id)})
    invalidate_caches()


def passages(owner_id: uuid.UUID, paper_ids: Sequence[uuid.UUID], chunk_ids: Sequence[str]) -> List[Dict[str, Any]]:
    """Passages by ID, e.g. the ones a note cites. IDs that are gone, or out of scope, are left out."""
    if not paper_ids or not chunk_ids:
        return []
    where = {"$and": [Scope(str(owner_id), tuple(str(p) for p in paper_ids)).where(),
                      {"chunk_id": {"$in": list(dict.fromkeys(chunk_ids))}}]}
    found = _store(owner_id)._collection.get(where=where, include=["documents", "metadatas"])
    return [{"content": content, "metadata": meta} for content, meta in zip(found["documents"], found["metadatas"])]


def warm_up() -> None:
    """Have Ollama load the embedding model, then load the reranker, so the first question doesn't wait.

    One after another, and in the order a question needs them: a question asked meanwhile then waits for
    the same loads (Ollama and _cross_encoder share them) instead of reading other files at the same time,
    which slows every load down on a hard disk.
    """
    settings = app_settings()
    if config.EMBEDDING_PROVIDER != "openai":  # a server elsewhere has nothing to load here
        try:
            vectorstore.get_embedding_function(settings.embedding_model, settings.embed_prefixes).embed_query("warm up")
        except Exception as e:
            print(f"The embedding model could not be loaded ahead of the first question: {e}")
    if settings.rerank:
        try:
            _cross_encoder(settings.rerank_model)
        except Exception as e:
            print(f"The reranker could not be loaded ahead of the first question: {e}")


def search(owner_id: uuid.UUID, paper_ids: Sequence[uuid.UUID], query: str, top_k: int = None,
           rerank: bool = True) -> List[Dict[str, Any]]:
    """Passages from the given papers of this owner, best first.

    Reranking takes 10 to 20 seconds per query without a GPU. Skip it when running several queries.
    Unlike rag.retriever.retrieve_documents, errors are raised: "the model server is down" must
    not look like "your papers don't cover this".
    """
    if not paper_ids:
        return []
    scope = Scope(owner_id=str(owner_id), paper_ids=tuple(str(p) for p in paper_ids))
    settings = app_settings()
    if not rerank:
        settings = replace(settings, rerank=False)
    return Retriever(settings, _store(owner_id), scope=scope).retrieve(query, top_k)
