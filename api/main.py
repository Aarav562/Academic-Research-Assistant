"""The web app: a JSON API under /api, and the built React frontend for everything else.

Run it with one worker process: uvicorn api.main:app
"""
import mimetypes
import threading
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from api import answering, auth, explorations, indexing, library
from api.db import get_db
from api.models import User
from api.routes import chats, explorations as exploration_routes, links, notes, papers, usage, voice
from utils import config
from utils.llm import check_inference
from voice import speech_to_text

FRONTEND = config.BASE_DIR / "frontend" / "dist"
for extension in (".js", ".mjs"):  # Windows may have these registered as text/plain, which browsers refuse to run
    mimetypes.add_type("text/javascript", extension)


def warm_up() -> None:
    """Load the models before the first question, one after another: on a hard disk, loading them
    at the same time slows each one down."""
    library.warm_up()
    if config.VOICE_ENABLED:
        speech_to_text.warm_up()


@asynccontextmanager
async def lifespan(app: FastAPI):
    answering.recover()
    explorations.recover()
    indexing.start()
    threading.Thread(target=warm_up, name="warm-up", daemon=True).start()
    yield
    indexing.stop()


app = FastAPI(title="ARA", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
for module in (auth, papers, chats, notes, links, exploration_routes, usage, voice):
    app.include_router(module.router)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    """Same {"detail": "<sentence>"} shape as every other error, so the UI can always show it."""
    first = error.errors()[0]
    field = ".".join(str(p) for p in first["loc"][1:])
    return JSONResponse({"detail": f"{field}: {first['msg']}" if field else first["msg"]}, status_code=422)


@app.get("/api/health", tags=["status"])
def health(db: Session = Depends(get_db)):
    """For load balancers: is the app up, and can it reach its database?"""
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(503, "Database unavailable.")
    return {"status": "ok"}


_inference = {"checked": None, "result": (True, "")}


@app.get("/api/status", tags=["status"])
def status(user: User = Depends(auth.current_user)):
    """Whether the model server works, checked at most every 15 seconds."""
    now = time.monotonic()
    if _inference["checked"] is None or now - _inference["checked"] > 15:
        _inference.update(result=check_inference(), checked=now)
    ok, problem = _inference["result"]
    return {"inference_ok": ok, "problem": problem, "max_upload_mb": config.MAX_UPLOAD_MB,
            "voices": config.AVAILABLE_VOICES if config.VOICE_ENABLED else None}


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    if path.startswith("api/") or not FRONTEND.is_dir():
        raise HTTPException(404, "Not found.")
    file = (FRONTEND / path).resolve()
    if path and file.is_file() and file.is_relative_to(FRONTEND.resolve()):
        cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
        return FileResponse(file, headers={"Cache-Control": cache})
    return FileResponse(FRONTEND / "index.html", headers={"Cache-Control": "no-cache"})
