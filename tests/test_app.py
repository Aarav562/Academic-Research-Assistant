"""Runs app.py headlessly with the agent, audio, Ollama and vector store stubbed out."""
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests
import streamlit as st
from streamlit.testing.v1 import AppTest

from utils import helpers

APP = str(Path(__file__).resolve().parent.parent / "app.py")
STATS = {"total_chunks": 0, "distinct_papers": 0, "paper_names": []}


class AppUITest(unittest.TestCase):
    def setUp(self):
        st.cache_data.clear()
        self.recorder = self.stub("audio_recorder_streamlit.audio_recorder", None)
        self.agent = self.stub("agents.agent.run_ara_agent", {"final_answer": "ans", "activities": [], "sources": []})
        self.ollama = self.stub("utils.helpers.check_ollama", (True, ""))
        self.stt = self.stub("voice.transcribe_audio", "spoken question")
        self.stub("voice.synthesize_speech", "")
        self.stub("rag.vectorstore.get_indexed_stats", STATS)
        self.stub("utils.helpers.load_research_ideas", [])
        self.app = AppTest.from_file(APP, default_timeout=60).run()

    def stub(self, target, value):
        p = patch(target, return_value=value)
        self.addCleanup(p.stop)
        return p.start()

    def click(self, label):
        next(b for b in self.app.button if b.label == label).click().run()

    def test_clear_chat_does_not_replay_old_recording(self):
        self.recorder.return_value = b"audio"
        self.app.run()
        self.assertEqual(len(self.app.session_state.messages), 2)
        self.click("Clear Chat")
        self.assertEqual((self.app.session_state.messages, self.stt.call_count, self.agent.call_count), ([], 1, 1))

        self.recorder.return_value = b"new audio"  # a new recording still works
        self.app.run()
        self.assertEqual(len(self.app.session_state.messages), 2)

    def test_agent_failure_is_shown_once_and_not_retried(self):
        self.agent.side_effect = ConnectionError("refused")
        self.ollama.return_value = (False, "Can't reach Ollama")
        self.app.chat_input[0].set_value("hi").run()
        self.assertFalse(self.app.exception)
        self.assertIn("Can't reach Ollama", self.app.session_state.messages[-1]["content"])
        self.app.run()
        self.assertEqual(self.agent.call_count, 1)

        self.agent.side_effect = None  # error replies are not passed on as conversation history
        self.app.chat_input[0].set_value("again").run()
        history = self.agent.call_args.args[1]
        self.assertFalse([m for m in history if m.get("is_error")])

    def test_sidebar_reports_ollama_status(self):
        self.assertIn("LLM Connected", self.app.sidebar.success[0].value)
        st.cache_data.clear()
        self.ollama.return_value = (False, "Can't reach Ollama")
        self.app.run()
        self.assertEqual(len(self.app.sidebar.success), 0)
        self.assertIn("Can't reach Ollama", self.app.sidebar.error[0].value)


class CheckOllamaTest(unittest.TestCase):
    def check(self, *installed):
        response = Mock(json=lambda: {"models": [{"name": n} for n in installed]})
        with patch.object(helpers, "LLM_MODEL", "llama3.2"), patch.object(helpers, "EMBEDDING_MODEL", "bge-m3"), \
                patch("requests.get", return_value=response):
            return helpers.check_ollama()

    def test_status(self):
        self.assertTrue(self.check("llama3.2:latest", "bge-m3:latest")[0])
        ok, problem = self.check("llama3.2:latest")
        self.assertFalse(ok)
        self.assertIn("ollama pull bge-m3", problem)
        with patch("requests.get", side_effect=requests.ConnectionError):
            self.assertFalse(helpers.check_ollama()[0])


if __name__ == "__main__":
    unittest.main()
