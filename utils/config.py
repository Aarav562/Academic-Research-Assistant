import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CHROMA_DIR = DATA_DIR / "chroma"
AUDIO_DIR = DATA_DIR / "audio"
RESEARCH_IDEAS_FILE = DATA_DIR / "research_ideas.json"


DATA_DIR.mkdir(parents=True, exist_ok=True)
CHROMA_DIR.mkdir(parents=True, exist_ok=True)
AUDIO_DIR.mkdir(parents=True, exist_ok=True)


OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "llama3.2")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "bge-m3")


# --- RAG pipeline (see eval/results/improvement_report.md for how these were chosen) ---
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
CLEAN_TEXT = True           # block-aware extraction, de-hyphenation, drop references/headers
EMBED_PREFIXES = False      # model-specific query/document task prefixes
CONTEXTUAL_HEADERS = True   # prepend "Paper: <title> | Section: <heading>" to each chunk
# SEARCH_TYPE / MMR_LAMBDA only apply on the dense-only path (USE_HYBRID = False and
# USE_RERANKER = False). With hybrid on, BM25 + dense are fused with RRF and MMR is not
# used, so these two settings have no effect on the shipped pipeline.
SEARCH_TYPE = "mmr"         # "similarity" | "mmr"
MMR_LAMBDA = 0.7
TOP_K = 8
FETCH_K = 20
USE_HYBRID = True           # BM25 + dense with Reciprocal Rank Fusion
USE_RERANKER = True         # cross-encoder reranking (~10 s/query on CPU; False = faster, slightly worse ranking)
RERANK_MODEL = "BAAI/bge-reranker-base"
RERANK_FETCH = 30
QUERY_TRANSFORM = "none"    # "none" | "multi_query" | "hyde"
PAPER_AWARE = False         # guarantee coverage of papers named in the question
PROMPT_STYLE = "baseline"   # "baseline" | "cited"


DEFAULT_TTS_VOICE = "en-US-AvaNeural"
AVAILABLE_VOICES = {
    "Ava (Female - Natural)": "en-US-AvaNeural",
    "Andrew (Male - Natural)": "en-US-AndrewNeural",
    "Sonia (Female - UK)": "en-GB-SoniaNeural",
    "Ryan (Male - UK)": "en-GB-RyanNeural"
}

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")