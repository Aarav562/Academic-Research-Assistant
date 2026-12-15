import types
import unittest
from unittest.mock import patch

from agents import agent
from utils import llm, trace


class Reply:
    def __init__(self, content="ok", tokens=(100, 20)):
        self.content = content
        self.usage_metadata = {"input_tokens": tokens[0], "output_tokens": tokens[1]}


class Inner:
    waited = 0.0

    def __init__(self, error=None):
        self.error = error

    def invoke(self, prompt):
        if self.error:
            raise self.error
        return Reply()


class TraceTest(unittest.TestCase):
    def test_nothing_is_recorded_outside_a_recording(self):
        llm._Traced(Inner(), "m").invoke("p")
        with trace.step("x"):
            pass
        self.assertIsNone(trace.current())

    def test_calls_and_searches_are_filed_under_their_step(self):
        with trace.recording() as t:
            with trace.step("write"):
                llm._Traced(Inner(), "m").invoke("p")
                trace.search("q", [{"metadata": {"score": 0.9}}, {"metadata": {"score": 0.2}}], 1.234)
            with self.assertRaises(ValueError), trace.step("check"):
                llm._Traced(Inner(ValueError("bad")), "judge").invoke("p")
        d = t.to_dict()
        self.assertEqual([s["name"] for s in d["steps"]], ["write", "check"])
        self.assertEqual([(c["step"], c["model"], c["tokens_in"], c["error"]) for c in d["calls"]],
                         [("write", "m", 100, None), ("check", "judge", None, "ValueError")])
        self.assertEqual(d["searches"], [{"step": "write", "query": "q", "passages": 2, "best": 0.9, "seconds": 1.23}])
        self.assertEqual((d["model_calls"], d["tokens_in"], d["tokens_out"]), (2, 100, 20))

    def test_rate_limit_waits_are_counted(self):
        inner = Inner()
        inner.waited = 12.5
        with trace.recording() as t:
            llm._Traced(inner, "m").invoke("p")
        self.assertEqual(t.to_dict()["waited"], 12.5)

    def test_the_agent_records_each_step(self):
        fake = types.SimpleNamespace(invoke=lambda prompt: Reply('{"tool": "direct_llm"}'))
        with patch.object(agent, "get_llm", return_value=llm._Traced(fake, "m")), trace.recording() as t:
            agent.run_ara_agent("hello", [])
        d = t.to_dict()
        self.assertEqual([s["name"] for s in d["steps"]], ["understand", "choose", "tool", "write", "check"])
        self.assertEqual([c["step"] for c in d["calls"]], ["choose", "write"])


if __name__ == "__main__":
    unittest.main()
