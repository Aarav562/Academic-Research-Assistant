from pathlib import Path
from typing import Optional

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
