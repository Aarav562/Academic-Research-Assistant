"""The one place that knows which server runs the models."""
import json
import re
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlsplit

import requests

from utils.config import (EMBEDDING_BASE_URL, EMBEDDING_PROVIDER, LLM_API_KEY, LLM_BASE_URL, LLM_MODEL,
                          LLM_NUM_CTX, LLM_PROVIDER, OLLAMA_BASE_URL, OLLAMA_KEEP_ALIVE)
from utils.helpers import check_ollama


def get_llm(temperature: float = 0.2, json_mode: bool = False, schema: Optional[Dict[str, Any]] = None,
            model: Optional[str] = None):
    """Chat model for the configured provider.

    ``json_mode`` asks for valid JSON; ``schema`` (a JSON schema) also fixes its shape.
    """
    model = model or LLM_MODEL
    if LLM_PROVIDER == "openai":
        from langchain_openai import ChatOpenAI

        kwargs: Dict[str, Any] = {}
        if schema:
            kwargs["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "schema": schema}}
        elif json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        return ChatOpenAI(model=model, base_url=LLM_BASE_URL or None, api_key=LLM_API_KEY or "none",
                          temperature=temperature, timeout=300, max_retries=2, model_kwargs=kwargs)

    from langchain_ollama import ChatOllama

    return ChatOllama(model=model, base_url=OLLAMA_BASE_URL, temperature=temperature, num_ctx=LLM_NUM_CTX,
                      reasoning=False, keep_alive=OLLAMA_KEEP_ALIVE,
                      format=schema or ("json" if json_mode else None))


def parse_json_object(text: str) -> Optional[Dict[str, Any]]:
    """The JSON object in a model reply, or None. Tolerates code fences, <think> blocks and chatter."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    for candidate in (text, text[text.find("{"): text.rfind("}") + 1]):
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def _check_openai(base_url: str, api_key: str) -> Tuple[bool, str]:
    try:
        response = requests.get(f"{base_url.rstrip('/')}/models", timeout=5,
                                headers={"Authorization": f"Bearer {api_key}"} if api_key else {})
    except requests.RequestException:
        return False, "The model server can't be reached."
    if response.status_code in (401, 403):
        return False, "The model server rejected the configured API key."
    if response.status_code >= 500:
        return False, "The model server is returning errors."
    return True, ""  # some providers don't implement /models, so a 404 is not a failure


def check_inference() -> Tuple[bool, str]:
    """Check that the chat and embedding servers respond. Returns (ok, problem)."""
    from utils.config import EMBEDDING_API_KEY

    if LLM_PROVIDER == "openai":
        ok, problem = _check_openai(LLM_BASE_URL or "https://api.openai.com/v1", LLM_API_KEY)
        if not ok:
            return ok, problem
    if EMBEDDING_PROVIDER == "openai" and (EMBEDDING_BASE_URL != LLM_BASE_URL or LLM_PROVIDER != "openai"):
        ok, problem = _check_openai(EMBEDDING_BASE_URL or "https://api.openai.com/v1", EMBEDDING_API_KEY)
        if not ok:
            return ok, problem
    if "ollama" in (LLM_PROVIDER, EMBEDDING_PROVIDER):
        ok, problem = check_ollama()
        if not ok and urlsplit(OLLAMA_BASE_URL).hostname not in ("localhost", "127.0.0.1", "::1"):
            # Anyone signed in can read this. The address and the fix are for whoever runs the server.
            print(f"Model server: {problem}")
            problem = "The model server isn't ready."
        return ok, problem
    return True, ""
