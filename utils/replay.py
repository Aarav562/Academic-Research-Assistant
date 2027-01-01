"""Recorded model replies, so tests can check the real model's behaviour without calling it.

Inside ``cassette(path)`` every model call made through ``utils.llm.get_llm`` is answered from the file.
The key is the prompt and the options (schema, JSON mode, temperature), not the model's name, so the
same recording works with any provider and in CI, where there is no model server.

A prompt with no recording fails the test and says so: a prompt changed, and the real model's reply to the
new one has to be looked at. With ``ARA_RECORD=1`` the missing replies are fetched from the real model and
saved, and recordings that no test asked for any more are dropped.
"""
import hashlib
import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

_lock = threading.Lock()
_current: Optional["Cassette"] = None


class MissingRecording(BaseException):
    """Not an Exception: the agent catches those on purpose (a failed check saves the answer unchecked), and a
    missing recording must fail the test instead of quietly taking that path."""


def _plain(prompt: Any) -> Any:
    """A prompt as JSON: a string, or a list of [role, text] for a list of messages."""
    if isinstance(prompt, str):
        return prompt
    out = []
    for m in prompt:
        if isinstance(m, (tuple, list)):
            out.append([str(m[0]), str(m[1])])
        else:  # a langchain message
            out.append([m.type, str(m.content)])
    return out


def key(prompt: Any, options: Dict[str, Any]) -> str:
    body = json.dumps({"prompt": _plain(prompt), "options": options}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:24]


class Cassette:
    def __init__(self, path: Path, record: bool):
        self.path, self.record = path, record
        self.saved: Dict[str, Dict[str, Any]] = (
            json.loads(path.read_text(encoding="utf-8")) if path.exists() else {})
        self.used: set = set()
        self.recorded = 0

    def reply(self, prompt: Any, options: Dict[str, Any], model: str, call):
        """The saved reply to this prompt. When recording, ``call()`` asks the real model for a missing one."""
        from langchain_core.messages import AIMessage

        k = key(prompt, options)
        with _lock:
            self.used.add(k)
            saved = self.saved.get(k)
        if saved is None:
            if not self.record:
                start = json.dumps(_plain(prompt), ensure_ascii=False)[:300]
                raise MissingRecording(
                    f"No recorded reply for this prompt, so a prompt or a test changed. Look at the real model's "
                    f"reply and save it: ARA_RECORD=1 python -m unittest tests.test_replay\nPrompt: {start}")
            reply = call()
            saved = {"model": model, "content": reply.content, "usage": dict(getattr(reply, "usage_metadata", None) or {}),
                     "prompt": json.dumps(_plain(prompt), ensure_ascii=False)[:200]}
            with _lock:
                self.saved[k] = saved
                self.recorded += 1
        return AIMessage(content=saved["content"], usage_metadata=saved["usage"] or None)

    def save(self) -> None:
        kept = {k: v for k, v in sorted(self.saved.items()) if k in self.used}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def recording() -> bool:
    return os.getenv("ARA_RECORD", "").strip().lower() in ("1", "true", "yes")


@contextmanager
def cassette(path: Path, record: Optional[bool] = None) -> Iterator[Cassette]:
    """Answer model calls from ``path`` while inside. Saves new recordings on the way out."""
    global _current
    c = Cassette(Path(path), recording() if record is None else record)
    _current = c
    try:
        yield c
    finally:
        _current = None
        if c.record:
            c.save()


def current() -> Optional[Cassette]:
    return _current


class Replayed:
    """A chat model whose replies come from the current cassette. ``llm`` is only called when recording."""

    def __init__(self, llm: Any, model: str, options: Dict[str, Any]):
        self.llm, self.model, self.options = llm, model, options

    def __getattr__(self, name):
        return getattr(self.llm, name)

    def invoke(self, prompt):
        c = current()
        return c.reply(prompt, self.options, self.model, lambda: self.llm.invoke(prompt))

    def invoke_streaming(self, prompt, on_text):
        """A streamed reply has the same text, so the recording of ``invoke`` serves; it arrives in one piece."""
        reply = self.invoke(prompt)
        on_text(reply.content)
        return reply
