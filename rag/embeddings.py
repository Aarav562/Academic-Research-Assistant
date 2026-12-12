import time
from functools import lru_cache
from typing import List, Tuple

from langchain_ollama import OllamaEmbeddings
from utils.config import (EMBEDDING_API_KEY, EMBEDDING_BASE_URL, EMBEDDING_MODEL, EMBEDDING_PROVIDER,
                          EMBED_QUERIES_ON_CPU, OLLAMA_BASE_URL, OLLAMA_KEEP_ALIVE)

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
        options = {**self._default_params, **({"num_gpu": 0} if EMBED_QUERIES_ON_CPU else {})}
        return self._retry(lambda t: self._client.embed(
            self.model, [t], options=options, keep_alive=self.keep_alive)["embeddings"][0], self.query_prefix + text)


@lru_cache(maxsize=8)
def get_embedding_function(model: str = EMBEDDING_MODEL, use_prefixes: bool = False):
    """Return a (cached) embeddings instance for the configured provider."""
    if EMBEDDING_PROVIDER == "openai":
        from langchain_openai import OpenAIEmbeddings

        # check_embedding_ctx_length=False sends plain text; the default sends OpenAI token IDs,
        # which other servers with the same API don't understand.
        return OpenAIEmbeddings(model=model, base_url=EMBEDDING_BASE_URL or None,
                                api_key=EMBEDDING_API_KEY or "none", check_embedding_ctx_length=False)
    q, d = prefixes_for(model) if use_prefixes else ("", "")
    return PrefixedOllamaEmbeddings(
        model=model,
        base_url=OLLAMA_BASE_URL,
        keep_alive=OLLAMA_KEEP_ALIVE,
        query_prefix=q,
        document_prefix=d,
    )
