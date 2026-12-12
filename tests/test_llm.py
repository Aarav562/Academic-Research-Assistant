"""Builds the real model clients (without calling a server)."""
import unittest
from unittest.mock import Mock, patch

import requests

from rag import embeddings
from utils import helpers, llm


class ClientTest(unittest.TestCase):
    def setUp(self):
        embeddings.get_embedding_function.cache_clear()
        self.addCleanup(embeddings.get_embedding_function.cache_clear)

    def test_ollama_chat(self):
        with patch.object(llm, "LLM_PROVIDER", "ollama"):
            self.assertEqual(llm.get_llm(json_mode=True).format, "json")
            self.assertEqual(llm.get_llm(schema={"type": "object"}, model="m").format, {"type": "object"})

    def test_ollama_embeds_questions_on_the_cpu_and_papers_on_the_gpu(self):
        with patch.object(embeddings, "EMBEDDING_PROVIDER", "ollama"):
            emb = embeddings.get_embedding_function("bge-m3")
        emb._client = Mock()
        emb._client.embed.return_value = {"embeddings": [[1.0]]}
        self.assertEqual(emb.embed_query("q"), [1.0])
        self.assertEqual(emb._client.embed.call_args.kwargs["options"]["num_gpu"], 0)
        emb.embed_documents(["d"])
        self.assertNotEqual(emb._client.embed.call_args.kwargs["options"].get("num_gpu"), 0)

    def test_openai_compatible_server(self):
        with patch.multiple(llm, LLM_PROVIDER="openai", LLM_BASE_URL="https://models.example/v1", LLM_API_KEY="k"):
            chat = llm.get_llm(json_mode=True, model="m")
            self.assertEqual((chat.openai_api_base, chat.model_name), ("https://models.example/v1", "m"))
            self.assertEqual(chat.model_kwargs["response_format"], {"type": "json_object"})
        with patch.multiple(embeddings, EMBEDDING_PROVIDER="openai", EMBEDDING_BASE_URL="https://models.example/v1"):
            emb = embeddings.get_embedding_function("bge-m3")
            self.assertEqual((emb.model, emb.check_embedding_ctx_length), ("bge-m3", False))


class CheckInferenceTest(unittest.TestCase):
    def check(self, **response):
        with patch.multiple(llm, LLM_PROVIDER="openai", EMBEDDING_PROVIDER="openai", LLM_BASE_URL="https://models.example/v1",
                            EMBEDDING_BASE_URL="https://models.example/v1"), patch("requests.get", **response):
            return llm.check_inference()

    def test_problems_do_not_expose_the_server(self):
        self.assertEqual(self.check(return_value=Mock(status_code=200)), (True, ""))
        self.assertTrue(self.check(return_value=Mock(status_code=404))[0])  # some servers don't list models
        for response in ({"return_value": Mock(status_code=401)}, {"return_value": Mock(status_code=502)},
                         {"side_effect": requests.ConnectionError("https://models.example/v1")}):
            ok, problem = self.check(**response)
            self.assertFalse(ok)
            self.assertNotIn("models.example", problem)

    def test_ollama_setup_help_is_only_shown_on_the_same_machine(self):
        for url, helps in (("http://localhost:11434", True), ("http://models.internal:11434", False)):
            with self.subTest(url), patch.multiple(llm, LLM_PROVIDER="ollama", OLLAMA_BASE_URL=url), \
                    patch("utils.helpers.OLLAMA_BASE_URL", url), patch("requests.get", side_effect=requests.ConnectionError):
                ok, problem = llm.check_inference()
                self.assertFalse(ok)
                self.assertEqual("ollama serve" in problem, helps)
                self.assertNotIn("models.internal", problem)


class ParseJsonTest(unittest.TestCase):
    def test_tolerates_chatter(self):
        for reply in ('{"a": 1}', '```json\n{"a": 1}\n```', '<think>{"b": 2}</think>{"a": 1}', 'Sure: {"a": 1} Done.'):
            with self.subTest(reply):
                self.assertEqual(llm.parse_json_object(reply), {"a": 1})
        for reply in ("", None, "no", "[1]", "{broken"):
            with self.subTest(reply):
                self.assertIsNone(llm.parse_json_object(reply))


class CheckOllamaTest(unittest.TestCase):
    def check(self, *installed):
        response = Mock(json=lambda: {"models": [{"name": n} for n in installed]})
        names = {"LLM_PROVIDER": "ollama", "EMBEDDING_PROVIDER": "ollama", "LLM_MODEL": "llama3.2",
                 "RESEARCH_MODEL": "llama3.2", "EMBEDDING_MODEL": "bge-m3"}
        with patch.multiple(helpers, **names), patch("requests.get", return_value=response):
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
