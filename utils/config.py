import os
from pathlib import Path
from dotenv import load_dotenv


load_dotenv()

# Base Paths
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CHROMA_DIR = DATA_DIR / "chroma"
RESEARCH_IDEAS_FILE = DATA_DIR / "research_ideas.json"


DATA_DIR.mkdir(parents=True, exist_ok=True)
CHROMA_DIR.mkdir(parents=True, exist_ok=True)

LLM_MODEL = "llama3.2:latest"
EMBEDDING_MODEL = "nomic-embed-text:latest"
OLLAMA_BASE_URL = "http://localhost:11434"


CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
TOP_K = 4