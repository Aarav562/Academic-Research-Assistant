"""Records what answering one question took: the time of each step, each model call and each search.

A trace is collected only inside ``recording()``. Model calls (utils/llm.py) and agent steps
(agents/agent.py) add to the trace of the thread they run in, so nothing has to be passed around.
LangGraph may run a step in another thread with a copy of the context; the copy points at the same
trace, so its records still arrive.
"""
import contextvars
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

_current: contextvars.ContextVar[Optional["Trace"]] = contextvars.ContextVar("trace", default=None)


class Trace:
    def __init__(self) -> None:
        self.started = time.monotonic()
        self.step = ""  # the step running now, so calls and searches can say where they happened
        self.steps: List[Dict[str, Any]] = []
        self.calls: List[Dict[str, Any]] = []
        self.searches: List[Dict[str, Any]] = []

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seconds": round(time.monotonic() - self.started, 2),
            "steps": self.steps,
            "calls": self.calls,
            "searches": self.searches,
            "model_calls": len(self.calls),
            "tokens_in": sum(c["tokens_in"] or 0 for c in self.calls),
            "tokens_out": sum(c["tokens_out"] or 0 for c in self.calls),
            "waited": round(sum(c["waited"] for c in self.calls), 2),
        }


def current() -> Optional[Trace]:
    return _current.get()


@contextmanager
def recording() -> Iterator[Trace]:
    trace = Trace()
    token = _current.set(trace)
    try:
        yield trace
    finally:
        _current.reset(token)


@contextmanager
def step(name: str) -> Iterator[None]:
    trace = current()
    if trace is None:
        yield
        return
    trace.step, started = name, time.monotonic()
    try:
        yield
    finally:
        trace.steps.append({"name": name, "seconds": round(time.monotonic() - started, 2)})
        trace.step = ""


def model_call(model: str, seconds: float, waited: float, reply: Any, error: Optional[BaseException] = None) -> None:
    trace = current()
    if trace is None:
        return
    usage = getattr(reply, "usage_metadata", None) or {}
    trace.calls.append({
        "step": trace.step,
        "model": model,
        "seconds": round(seconds, 2),
        "waited": round(waited, 2),  # of the seconds, how many were spent waiting out rate limits
        "tokens_in": usage.get("input_tokens"),
        "tokens_out": usage.get("output_tokens"),
        "error": type(error).__name__ if error else None,
    })


def search(query: str, passages: List[Dict[str, Any]], seconds: float) -> None:
    trace = current()
    if trace is None:
        return
    scores = [float(p.get("metadata", {}).get("score") or 0) for p in passages]
    trace.searches.append({"step": trace.step, "query": query[:300], "passages": len(passages),
                           "best": round(max(scores), 3) if scores else None, "seconds": round(seconds, 2)})
