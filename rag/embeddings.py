from langchain_ollama import OllamaEmbeddings
from utils.config import EMBEDDING_MODEL, OLLAMA_BASE_URL

def get_embedding_function():
    """Return configured local Ollama embeddings instance."""
    return OllamaEmbeddings(
        model=EMBEDDING_MODEL,
        base_url=OLLAMA_BASE_URL
    )