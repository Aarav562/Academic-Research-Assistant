"""The one place that knows which server runs the models."""
import json
import random
import re
import time
from typing import Any, Callable, Dict, Iterable, Optional, Tuple
from urllib.parse import urlsplit

import requests

from utils.config import (EMBEDDING_BASE_URL, EMBEDDING_PROVIDER, LLM_API_KEY, LLM_BASE_URL, LLM_FALLBACK_MODEL,
                          LLM_MODEL, LLM_NUM_CTX, LLM_PROVIDER, LLM_RATE_LIMIT_WAIT, OLLAMA_BASE_URL, OLLAMA_KEEP_ALIVE)
from utils import replay, trace
from utils.helpers import check_ollama
from utils.untrusted import messages

_DURATION = re.compile(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?")
_TRY_AGAIN = re.compile(r"try again in ([\d.hms]+)", re.IGNORECASE)
CONNECTION_RETRIES = 2


class ModelBusy(RuntimeError):
    """The model server turned a request away because of a rate limit. The message is for readers."""


def _seconds(text: Optional[str]) -> Optional[float]:
    """"11h2m24s", "1m26.4s", "39.795s", "500ms" or "2" as seconds."""
    if not text:
        return None
    text = text.strip().rstrip(".")
    try:
        return float(text)
    except ValueError:
        pass
    m = _DURATION.fullmatch(text)
    if not m or not any(m.groups()):
        return None
    h, mins, s, ms = (float(g) if g else 0.0 for g in m.groups())
    return h * 3600 + mins * 60 + s + ms / 1000


def _in_words(seconds: float) -> str:
    if seconds >= 5400:
        return f"about {round(seconds / 3600)} hours"
    if seconds >= 90:
        return f"about {round(seconds / 60)} minutes"
    return "a minute"


def rate_limit(error: Exception, model: str) -> Tuple[Optional[float], str]:
    """How long to wait before trying again, or None if waiting won't help soon; and what to tell readers."""
    message = str(getattr(error, "message", "") or error)
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None) or {}
    said = _seconds(next(iter(_TRY_AGAIN.findall(message)), None))
    if getattr(error, "status_code", None) == 413 or "request too large" in message.lower():
        return None, (f"This question needs more text than the model provider allows for {model} in a minute. "
                      "Choose fewer papers, or use a model with a higher limit.")
    daily = "per day" in message.lower() or headers.get("x-ratelimit-remaining-requests") == "0"
    if daily:
        reset = said or _seconds(headers.get("x-ratelimit-reset-requests")) or 0
        if reset <= 60:  # a daily limit that clears within the minute is worth waiting for
            return max(reset, 1.0), ""
        return None, f"The model provider's daily limit for {model} is used up. It resets in {_in_words(reset)}."
    wait = said or _seconds(headers.get("retry-after")) or 5.0
    return max(wait, 0.5), (f"The model provider's per-minute limit for {model} was reached and didn't clear "
                            "in time. Try again in a minute.")


def _gather(chunks: Iterable[Any], on_text: Callable[[str], None]):
    """Join a streamed reply into one message, calling ``on_text`` with the text so far as it grows."""
    from langchain_core.messages import AIMessage

    reply = None
    for chunk in chunks:
        reply = chunk if reply is None else reply + chunk
        if chunk.content:
            on_text(reply.content)
    return reply if reply is not None else AIMessage(content="")


def stream_into(llm, prompt, on_text: Callable[[str], None]):
    """``llm.invoke(prompt)``, calling ``on_text`` with the reply's text so far while it is written.

    If the call is tried again (a dropped connection, or another model after a rate limit), the text starts
    again, so ``on_text`` can be given a shorter text than before. A model that can't stream gets one call.
    """
    if hasattr(llm, "invoke_streaming"):
        return llm.invoke_streaming(prompt, on_text)
    if hasattr(llm, "stream"):
        return _gather(llm.stream(prompt), on_text)
    reply = llm.invoke(prompt)
    on_text(reply.content)
    return reply


class _Patient:
    """A chat model that waits out short rate limits and retries dropped connections.

    The provider's client gives up after a fixed number of quick retries, which on a free plan means either
    failing on a limit that clears in seconds or retrying a daily limit for hours. Here a per-minute limit
    is waited for as long as the provider asks, up to ``patience`` seconds in all, and a daily one fails at
    once with ModelBusy, whose message says when it resets.
    """

    def __init__(self, llm, model: str, patience: float):
        self.llm, self.model, self.patience = llm, model, patience
        self.waited = 0.0  # seconds the last call spent waiting before trying again

    def __getattr__(self, name):
        return getattr(self.llm, name)

    def _sleep(self, seconds: float) -> None:
        self.waited += seconds
        time.sleep(seconds)

    def invoke(self, prompt):
        return self._retrying(lambda: self.llm.invoke(prompt))

    def invoke_streaming(self, prompt, on_text: Callable[[str], None]):
        return self._retrying(lambda: _gather(self.llm.stream(prompt), on_text))

    def _retrying(self, call: Callable[[], Any]):
        import openai

        deadline, failures, self.waited = time.monotonic() + self.patience, 0, 0.0
        while True:
            try:
                return call()
            except (openai.RateLimitError, openai.APIStatusError) as e:
                if not isinstance(e, openai.RateLimitError) and e.status_code != 413:
                    if isinstance(e, openai.InternalServerError) and failures < CONNECTION_RETRIES:
                        failures += 1
                        self._sleep(2 ** failures)
                        continue
                    raise
                wait, problem = rate_limit(e, self.model)
                if wait is None or time.monotonic() + wait > deadline:
                    print(f"Model {self.model}: {e}")
                    raise ModelBusy(problem) from e
                self._sleep(wait + random.uniform(0, 0.5))  # requests that waited together shouldn't return together
            except openai.APIConnectionError:  # also timeouts
                if failures >= CONNECTION_RETRIES:
                    raise
                failures += 1
                self._sleep(2 ** failures)


class _Traced:
    """Sends our instructions apart from outside text (see utils.untrusted), and adds each call's model, time, rate-limit waits and tokens to the trace being recorded, if any."""

    def __init__(self, llm, model: str):
        self.llm, self.model = llm, model

    def __getattr__(self, name):
        return getattr(self.llm, name)

    def invoke(self, prompt):
        return self._traced(lambda: self.llm.invoke(messages(prompt)))

    def invoke_streaming(self, prompt, on_text: Callable[[str], None]):
        return self._traced(lambda: stream_into(self.llm, messages(prompt), on_text))

    def _traced(self, call: Callable[[], Any]):
        started, reply, error = time.monotonic(), None, None
        try:
            reply = call()
            return reply
        except BaseException as e:
            error = e
            raise
        finally:
            trace.model_call(self.model, time.monotonic() - started, getattr(self.llm, "waited", 0.0), reply, error)


class _Fallback:
    """Asks a second model when the first one is turned away by a rate limit (LLM_FALLBACK_MODEL).

    Providers count limits per model, so the second one usually still has room. Both calls are in the
    trace, the first with error ModelBusy. If the second is busy too, the reader is told why the first was.
    """

    def __init__(self, first: "_Traced", second: "_Traced"):
        self.first, self.second = first, second

    def __getattr__(self, name):
        return getattr(self.first, name)

    def invoke(self, prompt):
        return self._either(lambda llm: llm.invoke(prompt))

    def invoke_streaming(self, prompt, on_text: Callable[[str], None]):
        return self._either(lambda llm: llm.invoke_streaming(prompt, on_text))

    def _either(self, call: Callable[[Any], Any]):
        try:
            return call(self.first)
        except ModelBusy as busy:
            print(f"Model {self.first.model} is busy, so {self.second.model} answers instead.")
            try:
                return call(self.second)
            except ModelBusy:
                raise busy from None


def get_llm(temperature: float = 0.2, json_mode: bool = False, schema: Optional[Dict[str, Any]] = None,
            model: Optional[str] = None, patience: Optional[float] = None):
    """Chat model for the configured provider.

    ``json_mode`` asks for valid JSON; ``schema`` (a JSON schema) also fixes its shape. ``patience`` is how
    many seconds in all a call may wait out rate limits (default LLM_RATE_LIMIT_WAIT) before ModelBusy.
    Inside ``utils.replay.cassette`` the replies come from a recording instead.
    """
    model = model or LLM_MODEL
    recorded = replay.current() is not None

    def build(name: str):
        client = _client(name, temperature, json_mode, schema, patience)
        if recorded:
            client = replay.Replayed(client, name, {"temperature": temperature, "json_mode": json_mode, "schema": schema})
        return _Traced(client, name)

    llm = build(model)
    if LLM_PROVIDER == "openai" and LLM_FALLBACK_MODEL and LLM_FALLBACK_MODEL != model and not recorded:
        llm = _Fallback(llm, build(LLM_FALLBACK_MODEL))
    return llm


def _client(model: str, temperature: float, json_mode: bool, schema: Optional[Dict[str, Any]], patience: Optional[float]):
    if LLM_PROVIDER == "openai":
        from langchain_openai import ChatOpenAI

        kwargs: Dict[str, Any] = {}
        if schema:
            kwargs["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "schema": schema}}
        elif json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        chat = ChatOpenAI(model=model, base_url=LLM_BASE_URL or None, api_key=LLM_API_KEY or "none",
                          temperature=temperature, timeout=120, max_retries=0, stream_usage=True, model_kwargs=kwargs)
        return _Patient(chat, model, LLM_RATE_LIMIT_WAIT if patience is None else patience)

    from langchain_ollama import ChatOllama

    return ChatOllama(model=model, base_url=OLLAMA_BASE_URL, temperature=temperature, num_ctx=LLM_NUM_CTX,
                      reasoning=False, keep_alive=OLLAMA_KEEP_ALIVE, format=schema or ("json" if json_mode else None))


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
