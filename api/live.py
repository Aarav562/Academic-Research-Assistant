"""Answers being written, as they are right now, for the browser to watch (GET .../messages/{id}/stream).

This is kept in memory, so only this process sees it. That works while there is one API process (see CLAUDE.md).
With several, it would move to Postgres LISTEN/NOTIFY or Redis. The database stays the record: a page that
misses the stream still gets the answer by reading the chat, just later.
"""
import asyncio
import json
import threading
import uuid
from dataclasses import dataclass, field, replace
from typing import AsyncIterator, Dict, List, Optional

TICK = 0.1        # seconds between looks at a draft; also the most often an event is sent
KEEP_ALIVE = 15   # seconds of quiet before a comment line, so proxies don't close the connection


@dataclass
class Draft:
    steps: List[str] = field(default_factory=list)
    text: str = ""
    version: int = 0  # goes up with every change, so a watcher can tell there is something new


_lock = threading.Lock()
_drafts: Dict[uuid.UUID, Draft] = {}


def start(message_id: uuid.UUID) -> None:
    """The answer is queued. From now until ``finish``, it can be watched."""
    with _lock:
        _drafts[message_id] = Draft()


def update(message_id: uuid.UUID, *, steps: Optional[List[str]] = None, text: Optional[str] = None) -> None:
    with _lock:
        draft = _drafts.get(message_id)
        if draft is None:
            return
        changed = False
        if steps is not None and steps != draft.steps:
            draft.steps, changed = list(steps), True
        if text is not None and text != draft.text:
            draft.text, changed = text, True
        if changed:
            draft.version += 1


def finish(message_id: uuid.UUID) -> None:
    """Call after the answer is saved, so a watcher told that it's done finds it in the database."""
    with _lock:
        _drafts.pop(message_id, None)


def snapshot(message_id: uuid.UUID) -> Optional[Draft]:
    with _lock:
        draft = _drafts.get(message_id)
        return replace(draft, steps=list(draft.steps)) if draft else None


async def events(message_id: uuid.UUID) -> AsyncIterator[str]:
    """Server-sent events for one answer, ending with a "done" event once it is saved.

    The first event has the steps and the whole text so far. After that an event carries the steps only if
    they changed, and "more": the words added since the last event. If the text started again (the model
    was asked again), the event has the whole "text" instead.
    """
    version, steps, text, quiet = -1, None, "", 0.0
    while (draft := snapshot(message_id)) is not None:
        if draft.version != version:
            version, event = draft.version, {}
            if draft.steps != steps:
                event["steps"] = steps = draft.steps
            if draft.text != text:
                if text and draft.text.startswith(text):
                    event["more"] = draft.text[len(text):]
                else:
                    event["text"] = draft.text
                text = draft.text
            if event:
                yield f"data: {json.dumps(event)}\n\n"
                quiet = 0.0
        elif quiet >= KEEP_ALIVE:
            yield ": still writing\n\n"
            quiet = 0.0
        await asyncio.sleep(TICK)
        quiet += TICK
    yield "event: done\ndata: {}\n\n"
