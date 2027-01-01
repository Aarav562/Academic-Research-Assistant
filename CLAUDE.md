# Academic Research Assistant (ARA)

A web app for reading papers: upload PDFs, ask questions answered with citations to the page, write notes, link them, and get research approaches. FastAPI + Postgres + Chroma on the back end, React + TypeScript in `frontend/`. The README and `docs/` explain it for people; this file is what an agent needs to work on it.

## Layout

| Part | Where |
|---|---|
| Web app (React 19, TanStack Query, react-router) | `frontend/src/` (`pages/`, `components/`, `lib/api.ts`) |
| API, which also serves `frontend/dist` | `api/main.py`, `api/routes/` |
| Background answering and its citations | `api/answering.py`, `api/citations.py` |
| Answers shown while they're written (server-sent events) | `api/live.py`, `GET /api/chats/{id}/messages/{id}/stream`, `frontend/src/lib/draft.ts` |
| Checking cited sentences before an answer is saved (`CHECK_ANSWERS`) | `agents/verify.py`, `check_node` in `agents/agent.py` |
| Database schema | `api/models.py`, `migrations/versions/` (Alembic) |
| Question answering (LangGraph), links between notes, approaches | `agents/agent.py`, `agents/research.py`, `agents/prompts.py` |
| PDF processing and search (Chroma, BM25 with RRF, reranker) | `rag/` |
| Settings and the model server (with the fallback model) | `utils/config.py`, `utils/llm.py` |
| Daily question limit and the usage page's figures | `api/usage.py`, `api/routes/usage.py`, `frontend/src/pages/UsagePage.tsx` |
| Recorded model replies for tests | `utils/replay.py`, `tests/test_replay.py`, `tests/replay/` |
| Speech | `voice/` |
| Benchmarks and their results | `eval/`, `eval/results/`, `docs/evaluation.md` |

## Commands

```bash
python -m unittest discover -s tests        # all back-end tests, ~70 s; test_api needs DATABASE_URL (uses its own schema)
python -m unittest tests.test_citations     # one module; test_api alone is ~75 s, the others take seconds
ARA_RECORD=1 python -m unittest tests.test_replay   # after changing a prompt: records the real model's new replies (uses .env)
cd frontend && npm test && npm run build    # vitest, then tsc --noEmit and vite build
uvicorn api.main:app --reload               # API on :8000; `npm run dev` in frontend/ serves :5173 and proxies /api
alembic upgrade head                        # after pulling a new migration
```

Tests replace the models with stand-ins and must pass with no model server running. `test_replay` plays back replies a real model gave once; a prompt change makes it fail with `MissingRecording` until you record again and check the new replies. CI (`.github/workflows/checks.yml`) runs them with no `.env`, so `LLM_PROVIDER` is `ollama` there. With a local `.env` set to `LLM_PROVIDER=openai`, `test_agent.PlannerTest.test_uses_json_mode` fails; run with `LLM_PROVIDER=ollama` to match CI.

## Rules

- **Settings** live in `utils/config.py`, read from the environment. A new one goes in `.env.example` (and `deploy/.env.example` if production needs it) with a one-line explanation.
- **Retrieval defaults** (`CHUNK_SIZE`, `USE_HYBRID`, `RERANK_*`, `CONTEXTUAL_HEADERS` ...) were chosen by the benchmark in `eval/` (shipped config E8). Don't change one without running the retrieval eval and comparing with E8 (`/eval`).
- **Schema changes** need a new Alembic migration in `migrations/versions/`, numbered after the last. Never edit one that exists: it may have run on someone's database. The hooks refuse it.
- **Citations**: answers carry `[n]` markers that `api/citations.py` resolves to a page and an excerpt. Prompts must keep asking for them (`PROMPT_STYLE = "cited"`).
- **Outside text** (passages, paper titles, web results, notes) goes into a prompt only through `untrusted()`, after `UNTRUSTED_RULE` (`utils/untrusted.py`), so a PDF can't easily give the model orders.
- **One API process**: indexing and answering run in its background threads, so don't add workers or a second process.
- **Secrets**: never read, print or commit `.env` or `deploy/.env`. Settings deny reading them.
- **Writing**: plain, short sentences in comments, docs and UI text, as in the README. Commit subjects are imperative sentences without a prefix ("Find words spelled with ligatures in keyword search").

## Harness

`.claude/settings.json` and `.claude/hooks/harness.py` (standard library only; needs `python` on PATH):

- At session start, a line saying whether Postgres and Ollama answer.
- Before an edit: refuses changes to migrations that exist.
- When Claude finishes a turn: runs the tests for the Python files it changed (see `TESTS_FOR` in the hook) and, for `frontend/src`, `tsc` and vitest. A failure sends it back to fix. `ARA_HOOK_TESTS=0` turns this off.

Skills: `/eval` runs and compares the benchmarks, `/run-app` starts the app and checks it answers.

Machine-specific notes (paths, which model provider) go in `CLAUDE.local.md`, which is not committed.
