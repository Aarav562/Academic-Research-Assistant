import tempfile
import threading
import time
import unittest
from functools import lru_cache
from unittest.mock import patch

import pymupdf
from langchain_chroma import Chroma
from langchain_core.embeddings import Embeddings

from rag.ingest import build_chunks, index_chunks
from rag import retriever
from rag.retriever import _tokenize
from rag.settings import RAGSettings


class FakeEmbeddings(Embeddings):
    down = False

    def embed_documents(self, texts):
        if self.down:
            raise ConnectionError("ollama down")
        return [[1.0, float(len(t)), 1.0] for t in texts]

    def embed_query(self, text):
        return self.embed_documents([text])[0]


def pdf(*pages):
    doc = pymupdf.open()
    for text in pages:
        doc.new_page().insert_text((72, 72), text)
    return doc.tobytes()


class IngestTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Chroma keeps files locked on Windows
        self.addCleanup(tmp.cleanup)
        self.embeddings = FakeEmbeddings()
        self.store = Chroma(persist_directory=tmp.name, embedding_function=self.embeddings, collection_name="test-papers")

    def index(self, name, *pages):
        index_chunks(build_chunks(pdf(*pages), name, RAGSettings()), self.store)

    def texts(self):
        data = self.store._collection.get(include=["documents", "metadatas"])
        return sorted((m["source"], d.strip()) for m, d in zip(data["metadatas"], data["documents"]))

    def test_indexing_again_replaces_the_old_version(self):
        self.index("a.pdf", "old one", "old two")
        self.index("b.pdf", "other")
        self.index("a.pdf", "new one")
        self.assertEqual(self.texts(), [("a.pdf", "new one"), ("b.pdf", "other")])

    def test_a_failure_keeps_the_old_version(self):
        self.index("a.pdf", "old one")
        self.embeddings.down = True
        with self.assertRaises(ConnectionError):
            self.index("a.pdf", "new one")
        self.assertEqual(self.texts(), [("a.pdf", "old one")])


class KeywordSearchTest(unittest.TestCase):
    def test_words_with_ligatures_are_found(self):
        self.assertEqual(_tokenize("Ef\ufb01cient \ufb01ne-tuning"), ["efficient", "fine", "tuning"])


if __name__ == "__main__":
    unittest.main()


class RerankerLoadTest(unittest.TestCase):
    def test_callers_at_the_same_time_share_one_copy(self):
        # The warm-up and a first question both ask for the reranker while it is still loading.
        loads = []

        @lru_cache(maxsize=2)
        def slow_load(name):
            loads.append(name)
            time.sleep(0.3)
            return object()

        got = []
        with patch.object(retriever, "_load_cross_encoder", slow_load):
            callers = [threading.Thread(target=lambda: got.append(retriever._cross_encoder("reranker"))) for _ in range(3)]
            for c in callers:
                c.start()
            for c in callers:
                c.join()
        self.assertEqual(loads, ["reranker"])
        self.assertEqual(len(got), 3)
        self.assertTrue(got[0] is got[1] is got[2])
