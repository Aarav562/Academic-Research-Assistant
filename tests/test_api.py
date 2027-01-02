"""Runs the API against a real Postgres (in a schema of its own) and a real Chroma index.

Only the models are stand-ins. Skipped when DATABASE_URL is not set.
"""
import io
import json
import tempfile
import threading
import time
import types
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pymupdf
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from langchain_core.embeddings import Embeddings
from sqlalchemy import create_engine, func, select, text

from api import answering, db, indexing, library, live, storage
from utils import config
from utils.llm import ModelBusy
from voice import SpeechError

ROOT = Path(__file__).resolve().parent.parent
PASSWORD = "correct horse"


class FakeEmbeddings(Embeddings):
    down = False

    def embed_documents(self, texts):
        if FakeEmbeddings.down:
            raise ConnectionError("model server down")
        return [[1.0, float(len(t) % 7), 1.0] for t in texts]

    def embed_query(self, text):
        return self.embed_documents([text])[0]


class FakeLLM:
    """Plans a paper search, then replies with ``answer``."""

    answer = "Alpha improves recall [1]."
    unsupported: set = set()  # statements, counted from 1, that the citation check finds backed by no passage
    prompts: list = []
    error = None

    def __init__(self, json_mode=False, schema=None):
        self.json_mode, self.schema = json_mode, schema

    def invoke(self, prompt):
        if FakeLLM.error:
            raise FakeLLM.error
        if self.schema and "verdicts" in self.schema["properties"]:
            count = self.schema["properties"]["verdicts"]["minItems"]
            return types.SimpleNamespace(content=json.dumps({"verdicts": [
                {"statement": n, "backed_by": [] if n in FakeLLM.unsupported else [1], "problem": "Not in the passage."}
                for n in range(1, count + 1)]}))
        FakeLLM.prompts.append(prompt)
        tool = json.dumps({"tool": "search_research_papers"})
        return types.SimpleNamespace(content=tool if self.json_mode else FakeLLM.answer)


def pdf(*pages, **metadata) -> bytes:
    doc = pymupdf.open()
    for content in pages:
        page = doc.new_page()
        if content:
            page.insert_textbox((72, 72, 520, 700), content)
    doc.set_metadata(metadata)
    return doc.tobytes()


@unittest.skipUnless(config.DATABASE_URL, "DATABASE_URL is not set")
class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = f"ara_test_{uuid.uuid4().hex[:8]}"
        cls.admin = create_engine(db.database_url())
        with cls.admin.begin() as c:
            c.execute(text(f"CREATE SCHEMA {cls.schema}"))
        cls.addClassCleanup(cls.drop_schema)
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)  # Chroma keeps files locked on Windows
        cls.addClassCleanup(tmp.cleanup)

        separator = "&" if "?" in config.DATABASE_URL else "?"
        cls.enter(patch.object(config, "DATABASE_URL",
                               f"{db.database_url()}{separator}options=-csearch_path%3D{cls.schema}"))
        cls.enter(patch.object(config, "PAPERS_DIR", Path(tmp.name) / "papers"))
        cls.enter(patch("rag.vectorstore.CHROMA_DIR", Path(tmp.name) / "chroma"))
        cls.enter(patch("rag.vectorstore.get_embedding_function", lambda *a: FakeEmbeddings()))
        cls.enter(patch.object(config, "USE_RERANKER", False))
        cls.enter(patch("voice.speech_to_text.warm_up"))
        cls.enter(patch("agents.agent.get_llm", lambda temperature=0.2, json_mode=False, schema=None, **k: FakeLLM(json_mode, schema)))
        for cached in (db.get_engine, db._session_factory, library._store):
            cached.cache_clear()
            cls.addClassCleanup(cached.cache_clear)
        cls.addClassCleanup(lambda: db.get_engine().dispose())

        cls.alembic = Config(str(ROOT / "alembic.ini"))
        command.upgrade(cls.alembic, "head")
        from api.main import app

        cls.app = app
        cls.enter(TestClient(app))  # runs startup, so the indexing worker is live

    @classmethod
    def enter(cls, context):
        cls.enterClassContext(context)

    @classmethod
    def drop_schema(cls):
        with cls.admin.begin() as c:
            c.execute(text(f"DROP SCHEMA {cls.schema} CASCADE"))
        cls.admin.dispose()

    def setUp(self):
        FakeLLM.answer, FakeLLM.error, FakeLLM.prompts = "Alpha improves recall [1].", None, []
        FakeEmbeddings.down = False
        self.ann = self.user()

    def user(self) -> TestClient:
        client = TestClient(self.app)
        client.email = f"{uuid.uuid4().hex[:10]}@example.com"
        self.ok(client.post("/api/auth/signup", json={"email": client.email, "password": PASSWORD}), 201)
        return client

    def ok(self, response, status=200):
        self.assertEqual(response.status_code, status, response.text)
        return response.json() if response.content else None

    def wait(self, check, what):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if result := check():
                return result
            time.sleep(0.05)
        self.fail(f"Timed out waiting for {what}")

    def upload(self, client, data, name="paper.pdf", status=202):
        return self.ok(client.post("/api/papers", files={"file": (name, io.BytesIO(data), "application/pdf")}), status)

    def settled(self, client, paper_id):
        def check():
            paper = next(p for p in self.ok(client.get("/api/papers")) if p["id"] == paper_id)
            return paper if paper["status"] in ("ready", "failed") else None
        return self.wait(check, "indexing")

    def ready(self, client, *pages, name="paper.pdf"):
        paper = self.settled(client, self.upload(client, pdf(*pages), name)["id"])
        self.assertEqual(paper["status"], "ready", paper["error"])
        return paper

    def ask(self, client, question="What does Alpha improve?", chat_id=None, **settings):
        chat_id = chat_id or self.ok(client.post("/api/chats", json=settings), 201)["id"]
        self.ok(client.post(f"/api/chats/{chat_id}/messages", json={"content": question}), 202)
        return self.answered(client, chat_id)

    def answered(self, client, chat_id):
        def check():
            chat = self.ok(client.get(f"/api/chats/{chat_id}"))
            return chat if chat["messages"][-1]["status"] != "pending" else None
        return self.wait(check, "an answer")

    def count(self, model):
        with db.new_session() as s:
            return s.scalar(select(func.count()).select_from(model))

    def indexed_ids(self, paper):
        with db.new_session() as s:
            from api.models import Paper
            owner = s.get(Paper, uuid.UUID(paper["id"])).owner_id
        return library._store(owner)._collection.get(where={"paper_id": paper["id"]})["ids"]


class AuthTest(ApiTest):
    def test_session_lifecycle(self):
        self.assertEqual(self.ok(self.ann.get("/api/auth/me"))["email"], self.ann.email)
        self.ok(self.ann.post("/api/auth/logout"), 204)
        self.ok(self.ann.get("/api/auth/me"), 401)
        self.ok(self.ann.post("/api/auth/login", json={"email": self.ann.email.upper(), "password": PASSWORD}))
        self.ok(self.ann.get("/api/papers"))

    def test_everything_needs_a_login(self):
        anonymous = TestClient(self.app)
        some_id = uuid.uuid4()
        for path in ("papers", f"papers/{some_id}/file", "chats", f"chats/{some_id}", "notes", "links", "explorations", "status",
                     f"voice/messages/{some_id}"):
            with self.subTest(path):
                self.ok(anonymous.get(f"/api/{path}"), 401)
        self.ok(anonymous.get("/api/health"))

    def test_bad_credentials(self):
        taken = {"email": self.ann.email, "password": PASSWORD}
        self.ok(self.ann.post("/api/auth/signup", json=taken), 409)
        self.ok(self.ann.post("/api/auth/signup", json={"email": "x@example.com", "password": "short"}), 422)
        wrong = {"email": self.ann.email, "password": "wrong"}
        self.assertEqual([self.ann.post("/api/auth/login", json=wrong).status_code for _ in range(11)], [401] * 10 + [429])

    def test_signup_can_be_turned_off(self):
        with patch.object(config, "ALLOW_SIGNUP", False):
            self.ok(self.ann.post("/api/auth/signup", json={"email": "y@example.com", "password": PASSWORD}), 403)


class PaperTest(ApiTest):
    def test_upload_is_indexed_with_owner_paper_and_page(self):
        data = pdf("Alpha improves recall.\narXiv:2005.11401v4", "Beta is slower.", author="A. Author", title="The Alpha Paper")
        paper = self.settled(self.ann, self.upload(self.ann, data, "alpha.pdf")["id"])
        self.assertEqual([paper[k] for k in ("status", "page_count", "title", "authors", "year", "arxiv_id")],
                         ["ready", 2, "The Alpha Paper", "A. Author", 2020, "2005.11401"])
        owner = self.ok(self.ann.get("/api/auth/me"))["id"]
        metas = library._store(uuid.UUID(owner))._collection.get()["metadatas"]
        self.assertEqual({(m["owner_id"], m["paper_id"], m["page"]) for m in metas},
                         {(owner, paper["id"], 1), (owner, paper["id"], 2)})
        response = self.ann.get(f"/api/papers/{paper['id']}/file")
        self.assertEqual((response.content, response.headers["content-type"]), (data, "application/pdf"))
        self.assertTrue(response.headers["content-disposition"].startswith("inline"))

    def test_same_file_twice_is_one_paper(self):
        data = pdf("Alpha improves recall.")
        first = self.settled(self.ann, self.upload(self.ann, data, "a.pdf")["id"])
        again = self.upload(self.ann, data, "renamed.pdf")
        self.assertEqual((again["id"], again["status"], len(self.ok(self.ann.get("/api/papers")))), (first["id"], "ready", 1))
        self.assertEqual(len(list(config.PAPERS_DIR.rglob(f"{first['id']}.pdf"))), 1)

    def test_rejected_uploads_leave_nothing_behind(self):
        before = list(config.PAPERS_DIR.rglob("*.*"))
        self.upload(self.ann, b"plain text", "notes.pdf", status=422)
        self.upload(self.ann, b"", "empty.pdf", status=422)
        with patch.object(config, "MAX_UPLOAD_MB", 0):
            self.upload(self.ann, pdf("x"), "big.pdf", status=422)
        self.assertEqual(self.ok(self.ann.get("/api/papers")), [])
        self.assertEqual(list(config.PAPERS_DIR.rglob("*.*")), before)

    def test_unreadable_papers_fail_with_a_reason(self):
        damaged = self.settled(self.ann, self.upload(self.ann, b"%PDF-1.7 damaged")["id"])
        self.assertEqual(damaged["status"], "failed")
        self.assertIn("can't be opened", damaged["error"])
        self.assertIn("scanned", self.settled(self.ann, self.upload(self.ann, pdf(""))["id"])["error"])

    def test_retry_after_failure_adds_no_duplicates(self):
        FakeEmbeddings.down = True
        with patch.object(indexing, "check_inference", return_value=(False, "Can't reach the model server.")):
            data = pdf("Alpha improves recall.", "Beta is slower.")
            paper = self.settled(self.ann, self.upload(self.ann, data)["id"])
            self.assertEqual((paper["status"], paper["error"]), ("failed", "Can't reach the model server."))
            self.ok(self.ann.post(f"/api/papers/{paper['id']}/retry"), 202)  # still down: fails again
            self.settled(self.ann, paper["id"])
        FakeEmbeddings.down = False
        self.ok(self.ann.post(f"/api/papers/{paper['id']}/retry"), 202)
        paper = self.settled(self.ann, paper["id"])
        self.assertEqual((paper["status"], paper["error"]), ("ready", None))
        ids = self.indexed_ids(paper)
        self.assertEqual((len(ids), len(self.ok(self.ann.get("/api/papers")))), (2, 1))

        # Re-indexing everything, as a settings change does, gives the same entries again.
        with patch.object(library, "index_key", return_value="changed"):
            indexing.recover()
            indexing.wake()
            self.wait(lambda: self.settled(self.ann, paper["id"]), "re-indexing")
        self.assertEqual(sorted(self.indexed_ids(paper)), sorted(ids))

    def test_interrupted_indexing_resumes(self):
        from api.models import Paper
        paper = self.ready(self.ann, "Alpha improves recall.")
        with db.new_session() as s:
            s.get(Paper, uuid.UUID(paper["id"])).status = "processing"
            s.commit()
        indexing.recover()
        indexing.wake()
        self.assertEqual(self.settled(self.ann, paper["id"])["status"], "ready")

    def test_delete_removes_file_index_and_citations(self):
        paper = self.ready(self.ann, "Alpha improves recall.")
        chat = self.ask(self.ann)
        ids = self.indexed_ids(paper)
        self.assertTrue(ids)
        self.assertEqual(self.ann.get(f"/api/papers/{paper['id']}/cover").status_code, 200)
        owner = self.ok(self.ann.get("/api/auth/me"))["id"]
        self.ok(self.ann.delete(f"/api/papers/{paper['id']}"), 204)
        self.assertEqual(library._store(uuid.UUID(owner))._collection.get()["ids"], [])
        self.assertEqual(list(config.PAPERS_DIR.rglob(f"{paper['id']}*")), [])  # neither the PDF nor its cover
        self.assertEqual(self.ok(self.ann.get(f"/api/chats/{chat['id']}"))["messages"][-1]["citations"], [])

    def test_the_cover_is_the_first_page_and_is_drawn_once(self):
        paper = self.ready(self.ann, "Alpha improves recall.", "Beta is slower.")
        path = f"/api/papers/{paper['id']}/cover"
        first = self.ann.get(path)
        self.assertEqual((first.status_code, first.headers["content-type"]), (200, "image/jpeg"))
        picture = pymupdf.Pixmap(first.content)
        self.assertEqual((picture.width, round(picture.height / picture.width, 2)), (480, 1.42))  # A4, like the page
        with patch("api.storage.pymupdf.open", side_effect=AssertionError("drawn again")):
            self.assertEqual(self.ann.get(path).content, first.content)

    def test_the_cover_of_an_endless_page_is_cut_off(self):
        doc = pymupdf.open()
        doc.new_page(width=100, height=14000).insert_text((10, 50), "Alpha improves recall.")
        paper = self.upload(self.ann, doc.tobytes())
        picture = pymupdf.Pixmap(self.ann.get(f"/api/papers/{paper['id']}/cover").content)
        self.assertEqual((picture.width, picture.height), (480, 960))

    def test_a_damaged_paper_has_no_cover(self):
        damaged = self.settled(self.ann, self.upload(self.ann, b"%PDF-1.7 damaged")["id"])
        self.ok(self.ann.get(f"/api/papers/{damaged['id']}/cover"), 404)
        self.assertEqual([p.suffix for p in config.PAPERS_DIR.rglob(f"{damaged['id']}*")], [".pdf"])

    def test_excerpts_are_located_on_the_page(self):
        paper = self.ready(self.ann, "Intro.", "Alpha improves recall on long docu-\nments by a wide margin.")
        locate = lambda page, t: self.ok(self.ann.get(f"/api/papers/{paper['id']}/locate", params={"page": page, "text": t}))["rects"]
        rects = locate(2, "recall on long documents by a wide margin")
        self.assertTrue(rects and all(0 <= v <= 1 for r in rects for v in r), rects)
        self.assertEqual((locate(1, "Alpha improves recall"), locate(9, "Alpha")), ([], []))


class ChatTest(ApiTest):
    def test_answer_has_citations_of_retrieved_passages(self):
        paper = self.ready(self.ann, "Intro text only.", "Alpha improves recall by ten points.", name="alpha.pdf")
        FakeLLM.answer = "Alpha improves recall by ten points [1, 99]. Sure [42]."
        chat = self.ask(self.ann, "What does Alpha improve?")
        question, reply = chat["messages"]
        self.assertEqual((chat["title"], question["content"], reply["status"], reply["evidence"]),
                         ("What does Alpha improve?", "What does Alpha improve?", "complete", "cited"))
        self.assertEqual(reply["content"], "Alpha improves recall by ten points [1]. Sure.")  # unknown markers are dropped
        self.assertEqual(len(reply["citations"]), 1)
        citation = reply["citations"][0]
        self.assertEqual((citation["marker"], citation["paper"]["id"], citation["paper"]["filename"]), (1, paper["id"], "alpha.pdf"))
        pages = {1: "Intro text only.", 2: "Alpha improves recall by ten points."}
        self.assertEqual(citation["excerpt"], pages[citation["page"]])
        self.assertTrue(reply["activities"])
        self.assertEqual([s["name"] for s in reply["trace"]["steps"]], ["understand", "choose", "tool", "write", "check"])
        self.assertEqual([s["query"] for s in reply["trace"]["searches"]], ["What does Alpha improve?"])

    def events(self, client, chat_id, message_id, status=200):
        """The server-sent events of a reply's stream, as (event, data) pairs."""
        with client.stream("GET", f"/api/chats/{chat_id}/messages/{message_id}/stream") as response:
            self.assertEqual(response.status_code, status)
            if status != 200:
                return None
            self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
            self.assertIn("no-transform", response.headers["cache-control"])
            body = "".join(response.iter_text())
        out = []
        for event in body.strip().split("\n\n"):
            fields = dict(line.split(": ", 1) for line in event.splitlines() if not line.startswith(":"))
            out.append((fields.get("event", "message"), json.loads(fields["data"])))
        return out

    def test_a_reply_can_be_watched_while_it_is_written(self):
        from api.models import Message

        self.ready(self.ann, "Alpha improves recall by ten points.")
        chat_id = self.ok(self.ann.post("/api/chats", json={}), 201)["id"]
        with patch.object(answering, "submit", live.start):  # queued, and written below instead of by the model
            chat = self.ok(self.ann.post(f"/api/chats/{chat_id}/messages", json={"content": "What does Alpha improve?"}), 202)
        message_id = chat["messages"][-1]["id"]

        def write():
            for change in ({"steps": ["✓ Understood question"]}, {"text": "Alpha"}, {"text": "Alpha improves recall."}):
                time.sleep(0.3)
                live.update(uuid.UUID(message_id), **change)
            time.sleep(0.3)
            with db.new_session() as s:
                message = s.get(Message, uuid.UUID(message_id))
                message.status, message.content = "complete", "Alpha improves recall."
                s.commit()
            live.finish(uuid.UUID(message_id))

        threading.Thread(target=write).start()
        self.assertEqual(self.events(self.ann, chat_id, message_id), [
            ("message", {"steps": []}), ("message", {"steps": ["✓ Understood question"]}),
            ("message", {"text": "Alpha"}), ("message", {"more": " improves recall."}), ("done", {})])
        self.assertEqual(self.ok(self.ann.get(f"/api/chats/{chat_id}"))["messages"][-1]["content"], "Alpha improves recall.")

    def test_the_answer_is_saved_before_watchers_are_told_it_is_done(self):
        from api.models import Message

        self.ready(self.ann, "Alpha improves recall by ten points.")
        drafts, saved_when_done = [], []
        update, finish = live.update, live.finish

        def record_update(message_id, **change):
            if change.get("text"):
                drafts.append(change["text"])
            update(message_id, **change)

        def record_finish(message_id):
            with db.new_session() as s:
                saved_when_done.append(s.get(Message, message_id).status)
            finish(message_id)

        with patch.object(live, "update", record_update), patch.object(live, "finish", record_finish):
            chat = self.ask(self.ann)
        self.assertEqual(saved_when_done, ["complete"])
        self.assertEqual(drafts[-1], "Alpha improves recall [1].")
        self.assertEqual(self.events(self.ann, chat["id"], chat["messages"][-1]["id"]), [("done", {})])

    def test_only_the_owner_can_watch_a_reply(self):
        self.ready(self.ann, "Alpha improves recall by ten points.")
        chat = self.ask(self.ann)
        other_chat = self.ok(self.ann.post("/api/chats", json={}), 201)["id"]
        message_id = chat["messages"][-1]["id"]
        self.events(self.user(), chat["id"], message_id, status=404)
        self.events(TestClient(self.app), chat["id"], message_id, status=401)
        self.events(self.ann, other_chat, message_id, status=404)

    def test_unbacked_sentences_are_saved_without_their_citation(self):
        self.ready(self.ann, "Alpha improves recall by ten points.")
        FakeLLM.answer, FakeLLM.unsupported = "Alpha improves recall [1]. Alpha was made in 1999 [1].", {2}
        try:
            reply = self.ask(self.ann)["messages"][-1]
        finally:
            FakeLLM.unsupported = set()
        self.assertEqual(reply["content"], "Alpha improves recall [1]. Alpha was made in 1999.")
        self.assertEqual((reply["checks"]["status"], reply["checks"]["claims"], reply["checks"]["rewritten"]), ("checked", 2, False))
        self.assertEqual(reply["checks"]["unsupported"], [{"sentence": "Alpha was made in 1999.", "problem": "Not in the passage."}])
        self.assertEqual(len(reply["citations"]), 1)
        self.assertIn("Checked citations: 1 of 2", reply["activities"][-1])

    def test_only_selected_papers_are_searched(self):
        self.ready(self.ann, "Alpha improves recall.", name="a.pdf")
        second = self.ready(self.ann, "Beta improves precision.", name="b.pdf")
        chat = self.ask(self.ann, all_papers=False, paper_ids=[second["id"]])
        self.assertEqual(chat["paper_ids"], [second["id"]])
        self.assertEqual({c["paper"]["id"] for c in chat["messages"][-1]["citations"]}, {second["id"]})
        self.assertNotIn("Alpha improves recall.", FakeLLM.prompts[-1])

    def test_missing_evidence(self):
        self.ready(self.ann, "Alpha improves recall.")
        for answer, evidence in (("I couldn't find this in the uploaded papers.", "insufficient"), ("Yes, it does.", "uncited")):
            FakeLLM.answer = answer
            reply = self.ask(self.ann)["messages"][-1]
            self.assertEqual((reply["evidence"], reply["citations"]), (evidence, []))

    def test_nul_characters_do_not_break_an_answer(self):
        """Formula fonts in PDFs leave them behind, and Postgres refuses them."""
        paper = self.ready(self.ann, "Alpha improves recall.")
        passage = {"content": "Alpha \x00 improves recall.", "metadata": {
            "source": "paper.pdf", "title": "", "page": 1, "chunk_id": "c", "section": "\x00", "score": 1.0, "paper_id": paper["id"]}}
        with patch("api.library.search", return_value=[passage]):
            FakeLLM.answer = "Alpha\x00 improves recall [1]."
            reply = self.ask(self.ann)["messages"][-1]
        self.assertEqual((reply["status"], reply["content"]), ("complete", "Alpha improves recall [1]."), reply["error"])
        self.assertNotIn("\x00", reply["citations"][0]["excerpt"])
        note = self.ok(self.ann.post("/api/notes", json={"title": "a\x00b", "body": "\x00"}), 201)
        self.assertEqual((note["title"], note["body"]), ("ab", ""))
        self.assertEqual(db._to_json({"a": "x\x00y", "b": "\\u0000"}), '{"a": "xy", "b": "\\\\u0000"}')

    def test_failed_answer_can_be_retried(self):
        self.ready(self.ann, "Alpha improves recall.")
        FakeLLM.error = ConnectionError("down")
        with patch("api.answering.check_inference", return_value=(False, "Can't reach the model server.")):
            chat = self.ask(self.ann)
        reply = chat["messages"][-1]
        self.assertEqual((reply["status"], reply["error"]), ("failed", "Can't reach the model server."))
        FakeLLM.error = None
        self.ok(self.ann.post(f"/api/chats/{chat['id']}/messages/{reply['id']}/retry"), 202)
        messages = self.answered(self.ann, chat["id"])["messages"]
        self.assertEqual([(m["role"], m["status"]) for m in messages], [("user", "complete"), ("assistant", "complete")])
        self.assertEqual(messages[-1]["id"], reply["id"])

    def test_a_rate_limit_is_explained(self):
        self.ready(self.ann, "Alpha improves recall.")
        FakeLLM.error = ModelBusy("The model provider's daily limit for m is used up. It resets in about 11 hours.")
        try:
            reply = self.ask(self.ann)["messages"][-1]
        finally:
            FakeLLM.error = None
        self.assertEqual((reply["status"], reply["error"]), ("failed", str(ModelBusy(
            "The model provider's daily limit for m is used up. It resets in about 11 hours."))))

    def test_history_excludes_failures_and_old_markers(self):
        self.ready(self.ann, "Alpha improves recall.")
        chat = self.ask(self.ann, "First question?")
        FakeLLM.error = RuntimeError("boom")
        self.ask(self.ann, "Broken question?", chat["id"])
        FakeLLM.error = None
        self.ask(self.ann, "Second question?", chat["id"])
        prompt = FakeLLM.prompts[-1]
        self.assertIn("First question?", prompt)
        self.assertIn("Assistant: Alpha improves recall.\n", prompt)
        self.assertNotIn("Broken question?", prompt)

    def test_unfinished_papers_and_answers_are_explained(self):
        self.settled(self.ann, self.upload(self.ann, pdf(""))["id"])  # no text: indexing fails
        chat = self.ok(self.ann.post("/api/chats", json={}), 201)
        error = self.ok(self.ann.post(f"/api/chats/{chat['id']}/messages", json={"content": "Hi"}), 409)
        self.assertIn("could be indexed", error["detail"])

    def test_one_answer_at_a_time(self):
        self.ready(self.ann, "Alpha improves recall.")
        chat = self.ok(self.ann.post("/api/chats", json={}), 201)
        with patch("api.answering.submit"):
            send = lambda: self.ann.post(f"/api/chats/{chat['id']}/messages", json={"content": "Hi"})
            self.assertEqual([send().status_code, send().status_code], [202, 409])
        self.assertEqual(len(self.ok(self.ann.get(f"/api/chats/{chat['id']}"))["messages"]), 2)

    def test_restart_fails_unfinished_answers(self):
        from api import answering
        self.ready(self.ann, "Alpha improves recall.")
        chat = self.ok(self.ann.post("/api/chats", json={}), 201)
        with patch("api.answering.submit"):
            self.ok(self.ann.post(f"/api/chats/{chat['id']}/messages", json={"content": "Hi"}), 202)
        answering.recover()
        self.assertEqual(self.ok(self.ann.get(f"/api/chats/{chat['id']}"))["messages"][-1]["status"], "failed")

    def test_chats_can_be_listed_renamed_and_deleted(self):
        chat = self.ok(self.ann.post("/api/chats", json={"title": "Mine"}), 201)
        self.ok(self.ann.patch(f"/api/chats/{chat['id']}", json={"title": "Renamed"}))
        self.assertEqual([c["title"] for c in self.ok(self.ann.get("/api/chats"))], ["Renamed"])
        self.ok(self.ann.delete(f"/api/chats/{chat['id']}"), 204)
        self.ok(self.ann.get(f"/api/chats/{chat['id']}"), 404)


class NoteTest(ApiTest):
    def note(self, client=None, **body):
        return self.ok((client or self.ann).post("/api/notes", json={"title": "N", **body}), 201)

    def test_note_keeps_its_evidence_when_the_chat_is_deleted(self):
        paper = self.ready(self.ann, "Alpha improves recall.")
        chat = self.ask(self.ann)
        reply = chat["messages"][-1]
        note = self.note(body="Remember", message_id=reply["id"], citation_ids=[reply["citations"][0]["id"]] * 2)
        self.assertEqual((note["session"]["id"], note["message"]["id"], len(note["citations"])), (chat["id"], reply["id"], 1))
        self.ok(self.ann.delete(f"/api/chats/{chat['id']}"), 204)
        note = self.ok(self.ann.get("/api/notes"))[0]
        self.assertEqual((note["session"], note["message"], note["body"]), (None, None, "Remember"))
        self.assertEqual((note["citations"][0]["paper"]["id"], note["citations"][0]["excerpt"]), (paper["id"], "Alpha improves recall."))

    def test_edit_and_delete(self):
        self.ready(self.ann, "Alpha improves recall.")
        reply = self.ask(self.ann)["messages"][-1]
        note = self.note(citation_ids=[reply["citations"][0]["id"]])
        kept = note["citations"][0]["id"]
        edited = self.ok(self.ann.patch(f"/api/notes/{note['id']}", json={"body": "More", "citation_ids": [kept]}))
        self.assertEqual((edited["title"], edited["body"], edited["citations"][0]["id"]), ("N", "More", kept))
        edited = self.ok(self.ann.patch(f"/api/notes/{note['id']}", json={"citation_ids": []}))
        self.assertEqual(edited["citations"], [])
        self.ok(self.ann.patch(f"/api/notes/{note['id']}", json={"title": " ", "body": ""}), 422)
        self.ok(self.ann.delete(f"/api/notes/{note['id']}"), 204)
        self.assertEqual(self.ok(self.ann.get("/api/notes")), [])

    def test_links(self):
        a, b = self.note()["id"], self.note()["id"]
        new = lambda source, target, **k: self.ann.post("/api/links", json={
            "source_id": source, "target_id": target, "kind": "same_dataset", "reason": "Both use MS MARCO", **k})
        link = self.ok(new(a, b), 201)
        self.ok(new(b, a), 409)  # same pair and kind, other direction
        self.ok(new(a, a), 422)
        self.ok(new(a, b, kind="related"), 422)
        self.ok(new(a, b, kind="supports"), 201)
        self.ok(self.ann.patch(f"/api/links/{link['id']}", json={"kind": "supports"}), 409)
        self.ok(self.ann.delete(f"/api/links/{link['id']}"), 204)
        self.assertEqual([l["kind"] for l in self.ok(self.ann.get("/api/links"))], ["supports"])
        self.assertEqual(self.ok(new(b, a), 201)["id"], link["id"])  # linking by hand revives it
        self.ok(self.ann.delete(f"/api/notes/{a}"), 204)
        self.assertEqual(self.ok(self.ann.get("/api/links")), [])

    def test_import_of_streamlit_ideas(self):
        # As the old app wrote data/research_ideas.json
        ideas = [{"id": "idea_1_1718000000", "title": "Idea", "description": "Do X", "potential_approach": "Try Y",
                  "created_at": "10 June 2024, 08:13", "sources": ["a.pdf", "a.pdf"]}]
        self.assertEqual(self.ok(self.ann.post("/api/notes/import", json=ideas)), {"imported": 1, "skipped": 0})
        self.assertEqual(self.ok(self.ann.post("/api/notes/import", json=ideas)), {"imported": 0, "skipped": 1})
        note = self.ok(self.ann.get("/api/notes"))[0]
        self.assertEqual((note["title"], note["body"]), ("Idea", "Do X\n\nPotential approach:\nTry Y\n\nSources: a.pdf"))
        self.ok(self.ann.post("/api/notes/import", json={"not": "a list"}), 422)


class TopicEmbeddings(Embeddings):
    """Notes that share a first word are alike."""

    def embed_documents(self, texts):
        if FakeEmbeddings.down:
            raise ConnectionError("model server down")
        return [[1.0, 0.1] if t.startswith("Alpha") else [0.1, 1.0] for t in texts]

    def embed_query(self, text):
        return self.embed_documents([text])[0]


class ConnectTest(ApiTest):
    def setUp(self):
        super().setUp()
        self.compared = []
        for target, value in (("api.linking.get_embedding_function", lambda: TopicEmbeddings()),
                              ("api.linking.classify_link", self.classify)):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def classify(self, a, b):
        from agents.research import ProposedLink
        self.compared.append({a.name, b.name})
        return None if "Alpha 3" in (a.name, b.name) else ProposedLink(b.id, a.id, "supports", "Same finding.")

    def note(self, title, client=None):
        return self.ok((client or self.ann).post("/api/notes", json={"title": title, "body": "text"}), 201)

    def connect(self):
        """(compared, linked, remaining)"""
        return tuple(self.ok(self.ann.post("/api/links/connect")).values())

    def links(self):
        return self.ok(self.ann.get("/api/links"))

    def test_similar_notes_are_linked_once(self):
        one, two = self.note("Alpha 1"), self.note("Alpha 2")
        self.note("Beta")
        self.note("Alpha stolen", self.user())
        before = [n["updated_at"] for n in self.ok(self.ann.get("/api/notes"))]
        self.assertEqual(self.connect(), (1, 1, 0))
        self.assertEqual(self.compared, [{"Alpha 1", "Alpha 2"}])
        self.assertEqual([n["updated_at"] for n in self.ok(self.ann.get("/api/notes"))], before)
        link = self.links()[0]
        self.assertEqual((link["origin"], link["reason"], {link["source_id"], link["target_id"]}),
                         ("ai", "Same finding.", {one["id"], two["id"]}))
        self.assertGreater(link["similarity"], 0.9)
        self.assertEqual(self.connect(), (0, 0, 0))
        self.assertEqual(len(self.links()), 1)

    def test_a_deleted_link_does_not_come_back(self):
        one = self.note("Alpha 1")
        self.note("Alpha 2")
        self.connect()
        self.ok(self.ann.delete(f"/api/links/{self.links()[0]['id']}"), 204)
        self.ok(self.ann.patch(f"/api/notes/{one['id']}", json={"body": "new text"}))
        self.assertEqual(self.connect(), (0, 0, 0))
        self.assertEqual(self.links(), [])

    def test_every_similar_pair_is_linked_over_several_requests(self):
        for i in (1, 2, 4, 5):
            self.note(f"Alpha {i}")
        self.assertEqual([self.connect() for _ in range(4)], [(2, 2, 4), (2, 2, 2), (2, 2, 0), (0, 0, 0)])
        self.assertEqual(len(self.links()), 6)

    def test_open_suggestions_of_an_earlier_version_become_links(self):
        from api.db import new_session
        from api.models import NoteLink
        self.note("Alpha 1"), self.note("Alpha 2")
        self.connect()
        with new_session() as db:
            db.get(NoteLink, uuid.UUID(self.links()[0]["id"])).status = "suggested"
            db.commit()
        self.assertEqual(self.links(), [])
        self.assertEqual(self.connect(), (0, 1, 0))
        self.assertEqual(len(self.links()), 1)

    def test_pairs_without_a_link_are_compared_again_only_after_an_edit(self):
        one = self.note("Alpha 1")
        self.note("Alpha 3")
        self.assertEqual([self.connect(), self.connect()], [(1, 0, 0), (0, 0, 0)])
        self.ok(self.ann.patch(f"/api/notes/{one['id']}", json={"body": "new text"}))
        self.assertEqual(self.connect(), (1, 0, 0))

    def test_model_server_down(self):
        self.note("Alpha 1")
        FakeEmbeddings.down = True
        with patch("api.routes.links.check_inference", return_value=(False, "The model server isn't ready.")):
            self.assertEqual(self.ok(self.ann.post("/api/links/connect"), 503)["detail"], "The model server isn't ready.")


class ExplorationTest(ApiTest):
    FACTS = [{"text": "Alpha improves recall.", "quote": "Alpha improves recall on every benchmark.", "evidence": 0},
             {"text": "Alpha is cheap to run.", "quote": "Alpha is the cheapest method.", "evidence": 0}]

    def setUp(self):
        super().setUp()
        self.asked = []
        patcher = patch("api.explorations.propose_approaches", self.propose)
        patcher.start()
        self.addCleanup(patcher.stop)

    def propose(self, notes, links, passages):
        self.asked.append(([n.name for n in notes], [l.describe() for l in links], passages))
        return [{"question": "Does Alpha help Beta?", "why": "W", "test": "T", "facts": self.FACTS}]

    def note(self, title, client=None):
        return self.ok((client or self.ann).post("/api/notes", json={"title": title}), 201)["id"]

    def explore(self, *note_ids):
        started = self.ok(self.ann.post("/api/explorations", json={"note_ids": note_ids}), 202)
        return self.finished(started["id"])

    def finished(self, exploration_id):
        def check():
            found = next(e for e in self.ok(self.ann.get("/api/explorations")) if e["id"] == exploration_id)
            return found if found["status"] != "pending" else None
        return self.wait(check, "approaches")

    def test_facts_are_cited_or_flagged(self):
        paper = self.ready(self.ann, "Alpha improves recall on every benchmark.")
        a, b, c, d = (self.note(t) for t in ("Alpha", "Beta", "Gamma", "Delta"))
        link = lambda source, target, kind: self.ok(self.ann.post("/api/links", json={
            "source_id": source, "target_id": target, "kind": kind, "reason": "R"}), 201)["id"]
        link(a, b, "supports")
        self.ok(self.ann.delete(f"/api/links/{link(a, c, 'contradicts')}"), 204)
        result = self.explore(a)

        self.assertEqual((result["status"], result["error"]), ("complete", None))
        self.assertEqual([(n["name"], n["selected"]) for n in result["notes"]], [("Alpha", True), ("Beta", False)])
        self.assertEqual(self.asked[0][:2], (["Alpha", "Beta"], ['"Alpha" supports "Beta": R']))
        approach = result["approaches"][0]
        self.assertEqual([(f["text"], f["marker"]) for f in approach["facts"]], [("Alpha improves recall.", 1), ("Alpha is cheap to run.", None)])
        citation = result["citations"][0]
        self.assertEqual((citation["marker"], citation["paper"]["id"], citation["page"], citation["excerpt"]),
                         (1, paper["id"], 1, "Alpha improves recall on every benchmark."))
        # Its evidence can go into a note like that of an answer.
        note = self.ok(self.ann.post("/api/notes", json={"title": "Idea", "citation_ids": [citation["id"]]}), 201)
        self.ok(self.ann.delete(f"/api/explorations/{result['id']}"), 204)
        self.assertEqual(self.ok(self.ann.get("/api/explorations")), [])
        self.assertEqual(next(n for n in self.ok(self.ann.get("/api/notes")) if n["id"] == note["id"])["citations"][0]["page"], 1)

    def test_needs_a_paper(self):
        self.assertIn("Add a paper", self.ok(self.ann.post("/api/explorations", json={"note_ids": [self.note("A")]}), 409)["detail"])

    def test_failures_can_be_retried(self):
        self.ready(self.ann, "Alpha improves recall on every benchmark.")
        note = self.note("Alpha")
        with patch("api.explorations.propose_approaches", side_effect=ConnectionError("down")), \
                patch("api.explorations.check_inference", return_value=(False, "The model server isn't ready.")):
            failed = self.explore(note)
        self.assertEqual((failed["status"], failed["error"]), ("failed", "The model server isn't ready."))
        self.ok(self.ann.post(f"/api/explorations/{failed['id']}/retry"), 202)
        self.assertEqual(self.finished(failed["id"])["status"], "complete")

    def test_an_approach_without_any_support_is_not_shown(self):
        self.ready(self.ann, "Alpha improves recall on every benchmark.")
        note = self.note("Alpha")
        approach = lambda question, facts: {"question": question, "why": "W", "test": "T", "facts": facts}
        made_up, real = approach("Made up?", self.FACTS[1:]), approach("Real?", self.FACTS)
        with patch("api.explorations.propose_approaches", side_effect=[[made_up], [made_up, real]]) as propose:
            self.assertEqual([a["question"] for a in self.explore(note)["approaches"]], ["Real?"])
            self.assertEqual(propose.call_count, 2)  # nothing usable the first time
        with patch("api.explorations.propose_approaches", return_value=[made_up]):
            self.assertIn("backed by your papers", self.explore(note)["error"])

    def test_one_at_a_time_and_restart(self):
        from api import explorations
        self.ready(self.ann, "Alpha improves recall.")
        note = self.note("Alpha")
        with patch("api.explorations.submit"):
            send = lambda: self.ann.post("/api/explorations", json={"note_ids": [note]})
            started = self.ok(send(), 202)
            self.ok(send(), 409)
        explorations.recover()
        self.assertEqual(self.finished(started["id"])["status"], "failed")


class VoiceTest(ApiTest):
    def send(self, audio=b"recording"):
        return self.ann.post("/api/voice/transcriptions", files={"file": ("question.webm", audio, "audio/webm")})

    def test_recording_becomes_text(self):
        self.settled(self.ann, self.upload(self.ann, pdf("Alpha improves recall.", title="ColBERT: Late Interaction"))["id"])
        with patch("voice.transcribe_audio", return_value="How does ColBERT work?") as transcribe:
            self.assertEqual(self.ok(self.send()), {"text": "How does ColBERT work?"})
            transcribe.assert_called_once_with(b"recording", ["ColBERT: Late Interaction"])
            self.ok(self.send(b"x" * (5 * 1024 * 1024 + 1)), 422)
        for retryable, status in ((False, 422), (True, 503)):
            with patch("voice.transcribe_audio", side_effect=SpeechError("Reason.", retryable)):
                self.assertEqual(self.ok(self.send(), status)["detail"], "Reason.")

    def test_answers_are_read_aloud(self):
        self.ready(self.ann, "Alpha improves recall.")
        question, reply = self.ask(self.ann)["messages"]
        with patch("voice.synthesize_speech", return_value=b"mp3") as speak:
            response = self.ann.get(f"/api/voice/messages/{reply['id']}?voice=en-GB-RyanNeural")
            self.assertEqual((response.status_code, response.content, response.headers["content-type"]), (200, b"mp3", "audio/mpeg"))
            speak.assert_called_once_with(reply["content"], "en-GB-RyanNeural")
            self.ok(self.ann.get(f"/api/voice/messages/{reply['id']}?voice=nobody"), 422)
            self.ok(self.ann.get(f"/api/voice/messages/{question['id']}"), 409)

    def test_can_be_turned_off(self):
        self.assertIn("en-GB-RyanNeural", self.ok(self.ann.get("/api/status"))["voices"])
        with patch.object(config, "VOICE_ENABLED", False):
            self.assertIsNone(self.ok(self.ann.get("/api/status"))["voices"])
            self.ok(self.send(), 404)


class UsageTest(ApiTest):
    def test_questions_beyond_the_daily_limit_are_refused(self):
        self.ready(self.ann, "Alpha improves recall.")
        with patch.object(config, "DAILY_QUESTION_LIMIT", 2):
            self.assertEqual(self.ok(self.ann.get("/api/usage"))["left"], 2)
            chat = self.ask(self.ann)
            self.ask(self.ann, chat_id=chat["id"])
            refused = self.ann.post(f"/api/chats/{chat['id']}/messages", json={"content": "And now?"})
            self.assertEqual(refused.status_code, 429, refused.text)
            self.assertIn("2 questions today", refused.json()["detail"])
            self.assertEqual(len(self.ok(self.ann.get(f"/api/chats/{chat['id']}"))["messages"]), 4)  # nothing stored
            budget = self.ok(self.ann.get("/api/usage"))
            self.assertEqual((budget["limit"], budget["asked"], budget["left"]), (2, 2, 0))
            self.assertTrue(budget["resets_at"].endswith("T00:00:00+00:00"))
            self.assertEqual(self.ok(self.user().get("/api/usage"))["left"], 2)  # each account has its own

            with db.new_session() as s:  # questions of earlier days don't count
                s.execute(text("UPDATE messages SET created_at = created_at - interval '1 day'"))
                s.commit()
            self.assertEqual(self.ok(self.ann.get("/api/usage"))["left"], 2)
            self.ask(self.ann, chat_id=chat["id"])

    def test_no_limit_by_default(self):
        budget = self.ok(self.ann.get("/api/usage"))
        self.assertEqual((budget["limit"], budget["left"]), (None, None))

    def test_summary_adds_up_the_traces(self):
        from api.models import Message
        owner = uuid.UUID(self.ok(self.ann.get("/api/auth/me"))["id"])
        chat = uuid.UUID(self.ok(self.ann.post("/api/chats", json={}), 201)["id"])

        def call(model, tokens, error=None, waited=0.0):
            return {"step": "write", "model": model, "seconds": 1.0, "waited": waited, "tokens_in": tokens,
                    "tokens_out": 10, "error": error}

        def trace(seconds, calls, search=0.0):
            return {"seconds": seconds, "steps": [{"name": "tool", "seconds": search}, {"name": "write", "seconds": seconds - search}],
                    "calls": calls, "searches": [], "model_calls": len(calls), "tokens_in": sum(c["tokens_in"] for c in calls),
                    "tokens_out": 10 * len(calls), "waited": sum(c["waited"] for c in calls)}

        now = datetime.now(timezone.utc)
        rows = [
            dict(status="complete", evidence="cited", trace=trace(10.0, [call("small", 100)], search=8.0),
                 checks={"status": "checked", "unsupported": [{"sentence": "x"}], "rewritten": True}),
            dict(status="complete", evidence="cited", trace=trace(30.0, [call("small", 50, "ModelBusy", waited=12.0), call("big", 200)], search=24.0),
                 checks={"status": "unchecked", "unsupported": []}),
            dict(status="failed", error="The model provider's daily limit for small is used up."),
            dict(status="complete", evidence="general", created_at=now - timedelta(days=30)),  # outside the window
        ]
        with db.new_session() as s:
            for r in rows:
                s.add(Message(owner_id=owner, session_id=chat, role="assistant", **r))
            s.commit()

        got = self.ok(self.ann.get("/api/usage/summary?days=7"))
        self.assertEqual((got["answers"], got["failed"], got["traced"]), (3, 1, 2))
        self.assertEqual(got["seconds"], {"median": 20.0, "p90": 30.0})
        self.assertEqual(got["tokens"], {"in": 350, "out": 30, "per_answer": 190})
        self.assertEqual((got["model_calls"], got["fell_back"], got["waited"]), (3, 1, {"answers": 1, "seconds": 12.0}))
        self.assertEqual([(s["name"], s["share"]) for s in got["steps"]], [("tool", 0.8), ("write", 0.2)])
        self.assertEqual([(m["model"], m["calls"], m["failed"]) for m in got["models"]], [("small", 2, 1), ("big", 1, 0)])
        self.assertEqual(got["checks"], {"checked": 1, "flagged": 1, "unchecked": 1, "rewritten": 1})
        self.assertEqual(got["evidence"], {"cited": 2})
        self.assertEqual(got["failures"], [{"reason": "The model provider's daily limit for small is used up.", "count": 1}])
        self.assertEqual(len(got["by_day"]), 7)
        self.assertEqual(got["by_day"][-1]["answers"], 3)
        self.assertEqual(self.ok(self.user().get("/api/usage/summary"))["answers"], 0)  # only your own answers
        self.ok(self.ann.get("/api/usage/summary?days=0"), 422)

    def test_days_follow_the_readers_time_zone(self):
        from api.models import Message
        owner = uuid.UUID(self.ok(self.ann.get("/api/auth/me"))["id"])
        chat = uuid.UUID(self.ok(self.ann.post("/api/chats", json={}), 201)["id"])
        # 20:00 UTC yesterday is already 01:45 today in Nepal.
        evening = datetime.now(timezone.utc).replace(hour=20, minute=0, second=0, microsecond=0) - timedelta(days=1)
        with db.new_session() as s:
            s.add(Message(owner_id=owner, session_id=chat, role="assistant", status="complete", created_at=evening))
            s.commit()
        for offset, minutes in (("", 0), ("&offset=345", 345)):
            days = self.ok(self.ann.get(f"/api/usage/summary?days=3{offset}"))["by_day"]
            local = (evening + timedelta(minutes=minutes)).date().isoformat()
            self.assertEqual([d["date"] for d in days if d["answers"]], [local])
        self.assertNotEqual(evening.date(), (evening + timedelta(minutes=345)).date())


class IsolationTest(ApiTest):
    def test_two_users_never_see_each_other(self):
        bob = self.user()
        data = pdf("Alpha improves recall.")
        mine = self.settled(self.ann, self.upload(self.ann, data)["id"])
        theirs = self.settled(bob, self.upload(bob, data)["id"])  # the same file, yet a separate paper
        self.assertNotEqual(mine["id"], theirs["id"])
        chat = self.ask(self.ann)
        reply = chat["messages"][-1]
        citation = reply["citations"][0]["id"]
        note = self.ok(self.ann.post("/api/notes", json={"title": "Private", "citation_ids": [citation]}), 201)
        bobs_note = self.ok(bob.post("/api/notes", json={"title": "Bob"}), 201)
        with patch("api.explorations.submit"):
            exploration = self.ok(self.ann.post("/api/explorations", json={"note_ids": [note["id"]]}), 202)

        for method, path, body in (
            ("GET", f"papers/{mine['id']}/file", None), ("GET", f"papers/{mine['id']}/cover", None), ("GET", f"papers/{mine['id']}/locate?page=1&text=Alpha", None),
            ("POST", f"papers/{mine['id']}/retry", None), ("DELETE", f"papers/{mine['id']}", None),
            ("GET", f"chats/{chat['id']}", None), ("PATCH", f"chats/{chat['id']}", {"title": "x"}),
            ("POST", f"chats/{chat['id']}/messages", {"content": "x"}), ("DELETE", f"chats/{chat['id']}", None),
            ("POST", f"chats/{chat['id']}/messages/{reply['id']}/retry", None),
            ("GET", f"voice/messages/{reply['id']}", None),
            ("POST", "chats", {"all_papers": False, "paper_ids": [mine["id"]]}),
            ("PATCH", f"notes/{note['id']}", {"title": "x"}), ("DELETE", f"notes/{note['id']}", None),
            ("POST", "notes", {"title": "x", "session_id": chat["id"]}), ("POST", "notes", {"title": "x", "message_id": reply["id"]}),
            ("POST", "notes", {"title": "x", "citation_ids": [citation]}),
            ("POST", "links", {"source_id": bobs_note["id"], "target_id": note["id"], "kind": "supports", "reason": "x"}),
            ("POST", "explorations", {"note_ids": [note["id"]]}),
            ("POST", f"explorations/{exploration['id']}/retry", None), ("DELETE", f"explorations/{exploration['id']}", None),
        ):
            with self.subTest(f"{method} {path}"):
                self.ok(bob.request(method, f"/api/{path}", json=body), 404)
        self.assertEqual([p["id"] for p in self.ok(bob.get("/api/papers"))], [theirs["id"]])
        self.assertEqual(self.ok(bob.get("/api/chats")), [])
        self.assertEqual(self.ok(bob.get("/api/explorations")), [])
        self.assertEqual([n["title"] for n in self.ok(bob.get("/api/notes"))], ["Bob"])

    def test_vector_search_is_scoped(self):
        bob = self.user()
        mine = self.ready(self.ann, "Alpha improves recall.")
        ann_id, bob_id = (uuid.UUID(self.ok(c.get("/api/auth/me"))["id"]) for c in (self.ann, bob))
        paper_id = uuid.UUID(mine["id"])
        self.assertEqual(len(library.search(ann_id, [paper_id], "alpha")), 1)
        self.assertEqual(library.search(bob_id, [paper_id], "alpha"), [])
        # Even with the collections mixed up, the owner filter holds for both dense and BM25 search.
        with patch.object(library, "_store", return_value=library._store(ann_id)):
            self.assertEqual(library.search(bob_id, [paper_id], "alpha"), [])

    def test_database_refuses_references_across_owners(self):
        from sqlalchemy.exc import IntegrityError
        from api.models import Citation, Note
        mine = self.ready(self.ann, "Alpha improves recall.")
        bob_id = uuid.UUID(self.ok(self.user().get("/api/auth/me"))["id"])
        with db.new_session() as s:
            note = Note(owner_id=bob_id, title="x")
            s.add(note)
            s.flush()
            s.add(Citation(owner_id=bob_id, paper_id=uuid.UUID(mine["id"]), note_id=note.id, marker=1,
                           chunk_id="c", page=1, excerpt="x"))
            with self.assertRaises(IntegrityError):
                s.flush()


class MigrationTest(ApiTest):
    def test_models_match_migrations_and_can_be_rolled_back(self):
        command.check(self.alembic)
        command.downgrade(self.alembic, "base")
        command.upgrade(self.alembic, "head")


del ApiTest  # the base class has no tests of its own

if __name__ == "__main__":
    unittest.main()


class WarmUpTest(unittest.TestCase):
    """The models load one after another at startup: on a hard disk, loading them at the same time slows each one down."""

    def setUp(self):
        self.order = []
        embeddings = types.SimpleNamespace(embed_query=lambda text: self.order.append("embedding model"))
        for p in (patch.object(config, "USE_RERANKER", True), patch.object(config, "EMBEDDING_PROVIDER", "ollama"),
                  patch.object(library, "_cross_encoder", lambda name: self.order.append("reranker")),
                  patch("rag.vectorstore.get_embedding_function", lambda *a: embeddings),
                  patch("voice.speech_to_text.warm_up", lambda: self.order.append("speech model"))):
            p.start()
            self.addCleanup(p.stop)

    def test_models_load_in_turn(self):
        from api import main

        with patch.object(config, "VOICE_ENABLED", True):
            main.warm_up()
        self.assertEqual(self.order, ["embedding model", "reranker", "speech model"])  # as a question needs them

    def test_a_model_that_fails_to_load_does_not_stop_the_others(self):
        def ollama_down(text):
            raise ConnectionError("connection refused")

        down = types.SimpleNamespace(embed_query=ollama_down)
        with patch("rag.vectorstore.get_embedding_function", lambda *a: down), patch("builtins.print") as printed:
            library.warm_up()
        self.assertEqual(self.order, ["reranker"])
        self.assertIn("embedding model could not be loaded", printed.call_args.args[0])

    def test_an_embedding_server_elsewhere_is_not_called(self):
        with patch.object(config, "EMBEDDING_PROVIDER", "openai"):
            library.warm_up()
        self.assertEqual(self.order, ["reranker"])
