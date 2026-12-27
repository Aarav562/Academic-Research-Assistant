import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


BASE_DIR = Path(__file__).resolve().parent.parent
# Everything that must survive a restart (PDFs, vector index). Point it at a persistent volume in production.
DATA_DIR = Path(os.getenv("ARA_DATA_DIR") or BASE_DIR / "data")
CHROMA_DIR = DATA_DIR / "chroma"
PAPERS_DIR = DATA_DIR / "papers"


DATA_DIR.mkdir(parents=True, exist_ok=True)
CHROMA_DIR.mkdir(parents=True, exist_ok=True)
PAPERS_DIR.mkdir(parents=True, exist_ok=True)


def _flag(name: str, default: bool) -> bool:
    value = os.getenv(name, "").strip().lower()
    return default if not value else value in ("1", "true", "yes", "on")


# --- Model inference (see utils/llm.py) ---
# "ollama" talks to a local Ollama server. "openai" talks to any server with an OpenAI-compatible
# API (a hosted provider, vLLM, ...), using LLM_BASE_URL and LLM_API_KEY.
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "llama3.2")
# Used for linking notes and suggesting approaches. A 3B model is too weak for links (see eval/results/workspace).
RESEARCH_MODEL = os.getenv("RESEARCH_MODEL", "") or LLM_MODEL
LLM_NUM_CTX = int(os.getenv("LLM_NUM_CTX", "8192"))  # Ollama only; its default silently cuts long prompts

EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "").strip().lower() or LLM_PROVIDER
EMBEDDING_BASE_URL = os.getenv("EMBEDDING_BASE_URL", "") or LLM_BASE_URL
EMBEDDING_API_KEY = os.getenv("EMBEDDING_API_KEY", "") or LLM_API_KEY
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "bge-m3")
# Ollama only. Embedding a question is quick on the CPU, and it keeps a small GPU from swapping the
# chat model out and back in for every question (~24 s with 4 GB). Indexing still uses the GPU.
EMBED_QUERIES_ON_CPU = _flag("EMBED_QUERIES_ON_CPU", True)
# How alike two notes must be (0 to 1) before the model is asked how they relate. It only limits the number
# of calls: in eval/workspace_set.json, pairs worth linking scored 0.42 and up with bge-m3, and others up to
# 0.62. A lower value finds more links and takes longer. Other embedding models need another value.
LINK_MIN_SIMILARITY = float(os.getenv("LINK_MIN_SIMILARITY", "0.55"))
OLLAMA_KEEP_ALIVE = int(os.getenv("OLLAMA_KEEP_ALIVE", "1800"))  # seconds a model stays loaded
# OpenAI-compatible servers only. How many seconds a model call may wait out per-minute rate limits before
# it gives up and the reader is told the model is busy. A daily limit that is used up fails at once.
LLM_RATE_LIMIT_WAIT = float(os.getenv("LLM_RATE_LIMIT_WAIT", "60"))
# OpenAI-compatible servers only. A model to ask when the one asked first is turned away by a rate limit.
# Providers count limits per model, so it usually still has room. Empty: no second model.
LLM_FALLBACK_MODEL = os.getenv("LLM_FALLBACK_MODEL", "").strip()

# --- Web app ---
DATABASE_URL = os.getenv("DATABASE_URL", "")
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "50"))
ALLOW_SIGNUP = _flag("ALLOW_SIGNUP", True)
# How many questions each account may ask in a day (from midnight UTC). 0: no limit. With a shared API key
# that has a daily limit, set it so one person can't use up everyone's share.
DAILY_QUESTION_LIMIT = max(int(os.getenv("DAILY_QUESTION_LIMIT", "0") or 0), 0)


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
USE_RERANKER = _flag("USE_RERANKER", True)  # cross-encoder reranking (~10 s/query on CPU; False = faster, slightly worse ranking)
RERANK_MODEL = "BAAI/bge-reranker-base"
RERANK_FETCH = 15          # passages the reranker scores; 15 kept E8's quality at about half the time of 30
QUERY_TRANSFORM = "none"    # "none" | "multi_query" | "hyde"
PAPER_AWARE = True          # guarantee coverage of papers named in the question, or meant by "both papers"
# With the reranker, a search whose best passage scores below this found nothing relevant: it is worded
# again once, and if that finds nothing either, the answer says the papers don't cover it. On LoRA and
# ColBERT, questions the papers answer scored 0.99 or more, and questions they don't, 0.19 or less.
WEAK_SEARCH_SCORE = 0.3
PROMPT_STYLE = "cited"      # "baseline" | "cited" (the app needs [n] markers to resolve citations)
# Before an answer is saved, a model checks that each cited sentence is backed by its passages (agents/verify.py),
# and the answer is written again once if some aren't. Costs one or two more model calls per answer.
CHECK_ANSWERS = _flag("CHECK_ANSWERS", True)
CHECK_MODEL = os.getenv("CHECK_MODEL", "") or LLM_MODEL
# The check is optional, so it waits less for rate limits: past this, the answer is saved unchecked.
CHECK_RATE_LIMIT_WAIT = float(os.getenv("CHECK_RATE_LIMIT_WAIT", "15"))


# --- Voice ---
# Speech is turned into text on this server. Answers read aloud are sent to Microsoft's speech service.
VOICE_ENABLED = _flag("VOICE_ENABLED", True)
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "") or "base"  # "tiny" is faster, "small" hears better
DEFAULT_TTS_VOICE = "en-US-AvaNeural"
AVAILABLE_VOICES = {
    "en-US-AvaNeural": "Ava (US)",
    "en-US-AndrewNeural": "Andrew (US)",
    "en-GB-SoniaNeural": "Sonia (UK)",
    "en-GB-RyanNeural": "Ryan (UK)",
}

TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")