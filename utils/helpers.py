import json
import os
from datetime import datetime
from typing import List, Dict, Any, Tuple

import requests

from utils.config import (RESEARCH_IDEAS_FILE, OLLAMA_BASE_URL, LLM_MODEL, LLM_PROVIDER, RESEARCH_MODEL,
                          EMBEDDING_MODEL, EMBEDDING_PROVIDER)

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

def load_research_ideas() -> List[Dict[str, Any]]:
    """Load saved research ideas from local JSON file."""
    if not os.path.exists(RESEARCH_IDEAS_FILE):
        return []
    try:
        with open(RESEARCH_IDEAS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def save_research_idea(title: str, description: str, potential_approach: str, sources: List[str] = None) -> Dict[str, Any]:
    """Save a new research idea locally."""
    ideas = load_research_ideas()
    
    new_idea = {
        "id": f"idea_{len(ideas) + 1}_{int(datetime.now().timestamp())}",
        "title": title,
        "description": description,
        "potential_approach": potential_approach,
        "created_at": datetime.now().strftime("%d %B %Y, %H:%M"),
        "sources": sources or []
    }
    
    ideas.append(new_idea)
    
    with open(RESEARCH_IDEAS_FILE, "w", encoding="utf-8") as f:
        json.dump(ideas, f, indent=2)
        
    return new_idea

def delete_research_idea(idea_id: str) -> bool:
    """Delete a research idea by ID."""
    ideas = load_research_ideas()
    updated_ideas = [i for i in ideas if i.get("id") != idea_id]
    
    if len(ideas) == len(updated_ideas):
        return False
        
    with open(RESEARCH_IDEAS_FILE, "w", encoding="utf-8") as f:
        json.dump(updated_ideas, f, indent=2)
    return True