"""Watching an answer while it is written (api/live.py), without a server."""
import asyncio
import json
import unittest
import uuid
from unittest.mock import patch

from api import live


def read(event: str):
    """("done", {}), ("message", {...}) or ("comment", text) for one server-sent event."""
    if event.startswith(":"):
        return "comment", event[1:].strip()
    fields = dict(line.split(": ", 1) for line in event.strip().splitlines())
    return fields.get("event", "message"), json.loads(fields["data"])


class LiveTest(unittest.TestCase):
    def setUp(self):
        self.id = uuid.uuid4()
        live.start(self.id)
        self.addCleanup(live.finish, self.id)
        for name, value in (("TICK", 0.001), ("KEEP_ALIVE", 0.05)):
            p = patch.object(live, name, value)
            p.start()
            self.addCleanup(p.stop)

    def watch(self, *changes):
        """The events a watcher gets: one after it starts watching, then one after each change."""
        async def run():
            stream, got = live.events(self.id), []
            got.append(read(await anext(stream)))
            for change in changes:
                change()
                got.append(read(await anext(stream)))
            await stream.aclose()
            return got
        return asyncio.run(run())

    def test_words_are_sent_as_they_are_added(self):
        self.assertEqual(self.watch(
            lambda: live.update(self.id, steps=["✓ Understood question"]),
            lambda: live.update(self.id, text="Low-rank"),
            lambda: live.update(self.id, text="Low-rank adapters [1]."),
            lambda: live.finish(self.id),
        ), [
            ("message", {"steps": []}),
            ("message", {"steps": ["✓ Understood question"]}),
            ("message", {"text": "Low-rank"}),
            ("message", {"more": " adapters [1]."}),
            ("done", {}),
        ])

    def test_text_that_starts_again_is_sent_whole(self):
        live.update(self.id, text="From the first model")
        self.assertEqual(self.watch(lambda: live.update(self.id, text="From the second")), [
            ("message", {"steps": [], "text": "From the first model"}),
            ("message", {"text": "From the second"}),
        ])

    def test_a_quiet_stream_says_it_is_still_there(self):
        self.assertEqual(self.watch(lambda: None), [("message", {"steps": []}), ("comment", "still writing")])

    def test_an_answer_that_is_not_being_written_is_done_at_once(self):
        live.finish(self.id)
        self.assertEqual(asyncio.run(anext(live.events(self.id))), "event: done\ndata: {}\n\n")
        live.update(self.id, text="too late")  # an update after the end is ignored
        self.assertIsNone(live.snapshot(self.id))

    def test_a_snapshot_is_a_copy(self):
        live.update(self.id, steps=["one"])
        live.snapshot(self.id).steps.append("two")
        self.assertEqual(live.snapshot(self.id).steps, ["one"])


if __name__ == "__main__":
    unittest.main()
