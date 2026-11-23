from pathlib import Path
from typing import Any, Dict, Optional

from langchain_chroma import Chroma
from rag.embeddings import get_embedding_function
from rag.settings import RAGSettings, app_settings
from utils.config import CHROMA_DIR


def collection_name_for(settings: RAGSettings, prefix: str = "ara_papers") -> str:
    # Ingestion settings are baked into the name, so changing chunking or the
    # embedding model transparently uses a fresh collection instead of mixing
    # incompatible vectors.
    return f"{prefix}_{settings.ingest_key()}"


def get_vectorstore(
    settings: Optional[RAGSettings] = None,
    persist_dir: Optional[Path] = None,
    collection_name: Optional[str] = None,
) -> Chroma:
    """Get or initialize a Chroma instance (cosine space) for the given settings."""
    settings = settings or app_settings()
    return Chroma(
        persist_directory=str(persist_dir or CHROMA_DIR),
        embedding_function=get_embedding_function(settings.embedding_model, settings.embed_prefixes),
        collection_name=collection_name or collection_name_for(settings),
        collection_metadata={"hnsw:space": "cosine"},
    )


def clear_vectorstore() -> bool:
    """Safely clear Chroma vectorstore contents without hitting Windows file-locking issues."""
    try:
        collection = get_vectorstore()._collection
        existing_ids = collection.get(include=[])["ids"]
        if existing_ids:
            collection.delete(ids=existing_ids)
        return True
    except Exception as e:
        print(f"Error clearing vectorstore: {e}")
        return False


def get_indexed_stats() -> Dict[str, Any]:
    """Get vector store chunk count and paper statistics."""
    try:
        collection = get_vectorstore()._collection
        count = collection.count()
        sources = set()
        if count > 0:
            for meta in collection.get(include=["metadatas"]).get("metadatas", []):
                if meta and "source" in meta:
                    sources.add(meta["source"])
        return {
            "total_chunks": count,
            "distinct_papers": len(sources),
            "paper_names": list(sources),
        }
    except Exception:
        return {"total_chunks": 0, "distinct_papers": 0, "paper_names": []}
