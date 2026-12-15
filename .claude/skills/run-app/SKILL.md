---
name: run-app
description: Start ARA locally (API on :8000 serving the built web app, or the Vite dev server on :5173) and check that it answers, to see a change working in the real app. Use when asked to run, start, open or screenshot the app, or to check a change end to end.
---

# Start the app and check it

Use the project's Python (`./venv/Scripts/python.exe` on Windows, `./venv/bin/python` elsewhere). `CLAUDE.local.md` may hold this machine's paths.

1. **Services.** Postgres must answer at the `DATABASE_URL` host. If embeddings come from Ollama, it must be running (`ollama list` shows `bge-m3`). The SessionStart hook reports both. If one is down, tell the user how to start it rather than installing anything.
2. **Schema.** Run `alembic current`, and `alembic upgrade head` if it's behind.
3. **Pick a mode.**
   - Checking UI changes while editing: start `uvicorn api.main:app --reload` in the background, and `npm run dev` in `frontend/` also in the background. Open http://localhost:5173.
   - As people will use it: run `npm run build` in `frontend/`, then start `uvicorn api.main:app` in the background. Open http://localhost:8000.
   Run exactly one API process: indexing and answering live in its threads. If port 8000 is taken, check whether an earlier API is still running before starting another.
4. **Check it.** `curl -fs http://localhost:8000/api/health` must succeed. Then open the page in the built-in browser and look at the screen you changed. Sign-up is open by default. Use a throwaway account like `dev@example.test` and record its password in no file that gets committed.
5. **Questions and uploads** call the real models (Groq or Ollama), so they cost time and possibly money. Upload a paper from `eval/papers/` only when the change needs it.
6. When done, stop only the processes you started, by their task id.

Report what you checked and what you saw, including errors from the server log (the background task's output).
