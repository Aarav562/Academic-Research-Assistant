import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Base Paths
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CHROMA_DIR = DATA_DIR / "chroma"
AUDIO_DIR = DATA_DIR / "audio"
RESEARCH_IDEAS_FILE = DATA_DIR / "research_ideas.json"

# Ensure directories exist
DATA_DIR.mkdir(parents=True, exist_ok=True)
CHROMA_DIR.mkdir(parents=True, exist_ok=True)
AUDIO_DIR.mkdir(parents=True, exist_ok=True)

# Local Ollama Configurations
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "llama3.2")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "nomic-embed-text")

# RAG Configurations
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
TOP_K = 8

# Voice Layer Configurations
DEFAULT_TTS_VOICE = "en-US-AvaNeural"
AVAILABLE_VOICES = {
    "Ava (Female - Natural)": "en-US-AvaNeural",
    "Andrew (Male - Natural)": "en-US-AndrewNeural",
    "Sonia (Female - UK)": "en-GB-SoniaNeural",
    "Ryan (Male - UK)": "en-GB-RyanNeural"
}