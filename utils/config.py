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


GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")


GEMINI_MODEL = "gemini-2.5-flash"
EMBEDDING_MODEL = "models/text-embedding-004"


CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
TOP_K = 4