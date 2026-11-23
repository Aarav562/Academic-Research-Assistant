import time
from functools import lru_cache
from typing import List, Tuple

from langchain_ollama import OllamaEmbeddings
from utils.config import EMBEDDING_MODEL, OLLAMA_BASE_URL

# Task prefixes the embedding models were trained with. nomic-embed-text in
# particular degrades noticeably when they are omitted.
_PREFIXES = {
    "nomic-embed-text": ("search_query: ", "search_document: "),
    "mxbai-embed-large": ("Represent this sentence for searching relevant passages: ", ""),
}


def prefixes_for(model: str) -> Tuple[str, str]:
    base = model.split(":")[0]
    return _PREFIXES.get(base, ("", ""))


class PrefixedOllamaEmbeddings(OllamaEmbeddings):
    """OllamaEmbeddings that adds model-specific query/document prefixes."""

    query_prefix: str = ""
    document_prefix: str = ""

    def _retry(self, fn, arg):
        # Ollama occasionally refuses connections for a moment while it swaps models.
        for attempt in range(4):
            try:
                return fn(arg)
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(3 * (attempt + 1))

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return self._retry(super().embed_documents, [self.document_prefix + t for t in texts])

    def embed_query(self, text: str) -> List[float]:
        return self._retry(super().embed_query, self.query_prefix + text)


@lru_cache(maxsize=8)
def get_embedding_function(model: str = EMBEDDING_MODEL, use_prefixes: bool = False):
    """Return a (cached) local Ollama embeddings instance."""
    q, d = prefixes_for(model) if use_prefixes else ("", "")
    return PrefixedOllamaEmbeddings(
        model=model,
        base_url=OLLAMA_BASE_URL,
        query_prefix=q,
        document_prefix=d,
    )
