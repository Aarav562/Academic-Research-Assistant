import io
import tempfile
import unittest
from unittest.mock import patch

import pymupdf
from langchain_chroma import Chroma
from langchain_core.embeddings import Embeddings

from rag import ingest
from rag.settings import RAGSettings


class FakeEmbeddings(Embeddings):
    down = False

    def embed_documents(self, texts):
        if self.down:
            raise ConnectionError("ollama down")
        return [[1.0, float(len(t)), 1.0] for t in texts]

    def embed_query(self, text):
        return self.embed_documents([text])[0]


def pdf(name, *pages):
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    return upload(name, doc.tobytes())


def upload(name, data):
    f = io.BytesIO(data)
    f.name = name
    return f


class IngestTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Chroma keeps files locked on Windows
        self.addCleanup(tmp.cleanup)
        self.embeddings = FakeEmbeddings()
        self.store = Chroma(persist_directory=tmp.name, embedding_function=self.embeddings, collection_name="test-papers")
        p = patch.object(ingest, "get_vectorstore", return_value=self.store)
        p.start()
        self.addCleanup(p.stop)

    def index(self, *files):
        return ingest.process_and_index_pdfs(files, RAGSettings())

    def texts(self):
        data = self.store._collection.get(include=["documents", "metadatas"])
        return sorted((m["source"], d.strip()) for m, d in zip(data["metadatas"], data["documents"]))

    def test_reupload_replaces_old_version(self):
        self.index(pdf("a.pdf", "old one", "old two"), pdf("b.pdf", "other"))
        self.index(pdf("a.pdf", "new one"))
        self.assertEqual(self.texts(), [("a.pdf", "new one"), ("b.pdf", "other")])

    def test_failed_reupload_keeps_old_version(self):
        self.index(pdf("a.pdf", "old one"))
        self.embeddings.down = True
        with self.assertRaises(ConnectionError):
            self.index(pdf("a.pdf", "new one"))
        self.assertEqual(self.texts(), [("a.pdf", "old one")])

    def test_same_file_twice_is_indexed_once(self):
        f = pdf("a.pdf", "one")
        res = self.index(f, upload("a.pdf", f.getvalue()))
        self.assertEqual((res["processed_files"], len(self.texts())), (["a.pdf"], 1))

    def test_different_files_with_the_same_name_are_both_kept(self):
        self.index(pdf("a.pdf", "one"), pdf("a.pdf", "two"), pdf("a (2).pdf", "three"))
        self.assertEqual(self.texts(), [("a (2).pdf", "three"), ("a (3).pdf", "two"), ("a.pdf", "one")])

    def test_unreadable_files_do_not_stop_the_others(self):
        res = self.index(upload("bad.pdf", b"not a pdf"), upload("empty.pdf", b""), pdf("scan.pdf", ""), pdf("a.pdf", "one"))
        self.assertEqual(res["processed_files"], ["a.pdf"])
        self.assertEqual([f["file"] for f in res["failed_files"]], ["bad.pdf", "empty.pdf", "scan.pdf"])
        self.assertEqual(self.texts(), [("a.pdf", "one")])

    def test_upload_can_be_retried(self):
        f = pdf("a.pdf", "one")
        self.embeddings.down = True
        with self.assertRaises(ConnectionError):
            self.index(f)
        self.embeddings.down = False
        self.assertEqual(self.index(f)["processed_files"], ["a.pdf"])


if __name__ == "__main__":
    unittest.main()
