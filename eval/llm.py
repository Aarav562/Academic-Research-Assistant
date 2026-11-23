"""Deterministic, disk-cached Ollama client used for generation, judging and query transforms."""
import hashlib
import json
import re
import sqlite3
import time
from typing import Any, Dict, Optional, Tuple

import requests

from eval import CACHE_DIR
from utils.config import OLLAMA_BASE_URL

_DB_PATH = CACHE_DIR / "llm_cache.sqlite"


class _Cache:
    def __init__(self, path=_DB_PATH):
        self.conn = sqlite3.connect(str(path))
        self.conn.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)")

    def get(self, key: str) -> Optional[dict]:
        row = self.conn.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key: str, value: dict) -> None:
        self.conn.execute("INSERT OR REPLACE INTO kv VALUES (?, ?)", (key, json.dumps(value)))
        self.conn.commit()


_CACHE = _Cache()


class CachedLLM:
    """Calls Ollama's /api/generate at temperature 0 with a fixed seed and caches results.

    Tracks the *original* latency and token counts of cached calls so reported
    latency/cost reflect a cold run even when results come from cache.
    """

    def __init__(self, model: str, json_mode: bool = False, num_ctx: int = 8192, temperature: float = 0.0,
                 seed: int = 42, timeout: int = 900):
        self.model = model
        self.json_mode = json_mode
        self.options = {"temperature": temperature, "seed": seed, "num_ctx": num_ctx}
        self.timeout = timeout
        self.reset_meters()

    def reset_meters(self) -> None:
        self.real_seconds = 0.0      # wall time actually spent in Ollama
        self.virtual_seconds = 0.0   # time a cold (uncached) run would have spent
        self.prompt_tokens = 0
        self.output_tokens = 0
        self.calls = 0

    def _key(self, prompt: str, tag: str) -> str:
        payload = json.dumps([self.model, self.json_mode, self.options, tag, prompt], sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()

    def generate(self, prompt: str, tag: str = "") -> str:
        key = self._key(prompt, tag)
        hit = _CACHE.get(key)
        if hit is None:
            t0 = time.perf_counter()
            body = {
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "think": False,
                "keep_alive": "30m",
                "options": self.options,
            }
            if self.json_mode:
                body["format"] = "json"
            r = requests.post(f"{OLLAMA_BASE_URL}/api/generate", json=body, timeout=self.timeout)
            r.raise_for_status()
            data = r.json()
            elapsed = time.perf_counter() - t0
            text = re.sub(r"<think>.*?</think>", "", data.get("response", ""), flags=re.DOTALL).strip()
            hit = {
                "text": text,
                "seconds": elapsed,
                "prompt_tokens": data.get("prompt_eval_count", 0),
                "output_tokens": data.get("eval_count", 0),
            }
            _CACHE.put(key, hit)
            self.real_seconds += elapsed
        self.virtual_seconds += hit["seconds"]
        self.prompt_tokens += hit["prompt_tokens"]
        self.output_tokens += hit["output_tokens"]
        self.calls += 1
        return hit["text"]

    __call__ = generate

    def json(self, prompt: str, retries: int = 2) -> Dict[str, Any]:
        """Generate and parse a JSON object; retries with a different tag on parse failure."""
        last = ""
        for attempt in range(retries + 1):
            last = self.generate(prompt, tag=f"try{attempt}" if attempt else "")
            parsed = parse_json(last)
            if parsed is not None:
                return parsed
        raise ValueError(f"Could not parse JSON from {self.model}: {last[:300]}")


def parse_json(text: str) -> Optional[Dict[str, Any]]:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else {"items": obj}
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                return None
    return None


def timed(fn, *args, **kwargs) -> Tuple[Any, float]:
    t0 = time.perf_counter()
    out = fn(*args, **kwargs)
    return out, time.perf_counter() - t0
