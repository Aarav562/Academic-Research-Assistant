from langchain_google_genai import GoogleGenerativeAIEmbeddings
from utils.config import GOOGLE_API_KEY, EMBEDDING_MODEL

def get_embedding_function():
    """Return configured Gemini embeddings instance."""
    if not GOOGLE_API_KEY:
        raise ValueError("GOOGLE_API_KEY is missing. Please set it in your .env file.")
        
    return GoogleGenerativeAIEmbeddings(
        model=EMBEDDING_MODEL,
        google_api_key=GOOGLE_API_KEY
    )