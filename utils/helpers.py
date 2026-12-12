from typing import Tuple

import requests

from utils.config import (EMBEDDING_MODEL, EMBEDDING_PROVIDER, LLM_MODEL, LLM_PROVIDER, OLLAMA_BASE_URL,
                          RESEARCH_MODEL)


def check_ollama(timeout: float = 2.0) -> Tuple[bool, str]:
    """Check that Ollama is running and has the configured models. Returns (ok, problem)."""
    try:
        response = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=timeout)
        response.raise_for_status()
        installed = {m["name"] for m in response.json().get("models", [])}
    except Exception:
        return False, f"Can't reach Ollama at {OLLAMA_BASE_URL}. Start it with `ollama serve`."

    needed = {LLM_MODEL, RESEARCH_MODEL} if LLM_PROVIDER == "ollama" else set()
    if EMBEDDING_PROVIDER == "ollama":
        needed.add(EMBEDDING_MODEL)
    missing = [m for m in sorted(needed) if m not in installed and f"{m}:latest" not in installed]
    if missing:
        return False, "Missing Ollama model. Run: " + ", ".join(f"`ollama pull {m}`" for m in missing)
    return True, ""
