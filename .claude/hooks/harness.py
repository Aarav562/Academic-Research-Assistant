"""Claude Code hooks for this repo. Standard library only, so any Python 3 can run it.

    harness.py status   SessionStart: says whether Postgres and the model server answer
    harness.py guard    PreToolUse (Edit|Write): refuses edits to migrations that already exist
    harness.py track    PostToolUse (Edit|Write): remembers which files this turn changed
    harness.py check    Stop: runs the tests for those files; a failure sends Claude back to fix it

Tests run the way CI runs them (LLM_PROVIDER=ollama, so a local .env pointing at another provider
doesn't break tests that expect the default). Set ARA_HOOK_TESTS=0 to turn the Stop check off.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
STATE_DIR = Path(tempfile.gettempdir()) / "ara-claude-hooks"

# Which test modules cover which part of the code. test_api is slow (over a minute) and needs Postgres.
TESTS_FOR = {
    "agents/": ["test_agent", "test_calculator", "test_research", "test_verify", "test_replay"],
    "api/citations.py": ["test_citations", "test_api"],
    "api/live.py": ["test_live", "test_api"],
    "api/": ["test_api"],
    "migrations/": ["test_api"],
    "rag/": ["test_ingest", "test_llm"],
    "utils/": ["test_llm", "test_agent", "test_trace", "test_replay"],
    "voice/": ["test_voice"],
}


def read_input() -> dict:
    try:
        return json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return {}


def relative(path: str) -> str | None:
    try:
        return Path(path).resolve().relative_to(ROOT.resolve()).as_posix()
    except (ValueError, OSError):
        return None


def state_file(session_id: str) -> Path:
    STATE_DIR.mkdir(exist_ok=True)
    return STATE_DIR / f"{session_id or 'default'}.json"


def python() -> str:
    for candidate in (ROOT / "venv/Scripts/python.exe", ROOT / "venv/bin/python", ROOT / ".venv/bin/python"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def reachable(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def env_value(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    env = ROOT / ".env"
    if env.exists():  # read only the one variable; the file holds keys that must not be printed
        for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == name:
                return value.strip().strip('"').strip("'")
    return ""


def status() -> None:
    lines = []
    db = urlparse(env_value("DATABASE_URL").replace("+psycopg", ""))
    if db.hostname:
        up = reachable(db.hostname, db.port or 5432)
        lines.append(f"Postgres at {db.hostname}:{db.port or 5432}: {'up' if up else 'NOT reachable (test_api will fail or skip)'}")
    else:
        lines.append("DATABASE_URL is not set: test_api will be skipped")
    provider = env_value("LLM_PROVIDER") or "ollama"
    ollama = urlparse(env_value("OLLAMA_BASE_URL") or "http://localhost:11434")
    if provider == "ollama" or (env_value("EMBEDDING_PROVIDER") or provider) == "ollama":
        up = reachable(ollama.hostname or "localhost", ollama.port or 11434)
        lines.append(f"Ollama at {ollama.netloc}: {'up' if up else 'NOT running (start it before running the app)'}")
    lines.append(f"Chat provider: {provider}, LLM_MODEL={env_value('LLM_MODEL') or 'llama3.2'}")
    print("Local services:\n- " + "\n- ".join(lines))


def guard(data: dict) -> None:
    path = relative(data.get("tool_input", {}).get("file_path", ""))
    if path and path.startswith("migrations/versions/") and (ROOT / path).exists():
        print(f"{path} is a migration that may already have run on someone's database. "
              "Don't change it: add a new migration in migrations/versions/ instead.", file=sys.stderr)
        sys.exit(2)


def track(data: dict) -> None:
    path = relative(data.get("tool_input", {}).get("file_path", ""))
    if not path:
        return
    file = state_file(data.get("session_id", ""))
    changed = set(json.loads(file.read_text())) if file.exists() else set()
    changed.add(path)
    file.write_text(json.dumps(sorted(changed)))


def tests_for(changed: list[str]) -> list[str]:
    modules = []
    for path in changed:
        if path.startswith("tests/test_") and path.endswith(".py"):
            modules.append(Path(path).stem)
            continue
        if not path.endswith(".py"):
            continue
        for prefix, tests in TESTS_FOR.items():
            if path.startswith(prefix):
                modules += tests
                break
    return sorted(set(modules), key=modules.index)


def run(cmd: list[str], cwd: Path, env: dict, timeout: int) -> tuple[bool, str]:
    try:
        done = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, shell=os.name == "nt" and cmd[0] == "npx")
    except subprocess.TimeoutExpired:
        return False, f"timed out after {timeout} s"
    return done.returncode == 0, (done.stdout + done.stderr)[-3000:]


def check(data: dict) -> None:
    file = state_file(data.get("session_id", ""))
    if data.get("stop_hook_active") or os.environ.get("ARA_HOOK_TESTS") == "0" or not file.exists():
        return
    changed = json.loads(file.read_text())
    file.unlink()
    env = {**os.environ, "LLM_PROVIDER": "ollama", "PYTHONIOENCODING": "utf-8"}
    failures = []

    modules = tests_for(changed)
    if modules:
        ok, out = run([python(), "-m", "unittest", *[f"tests.{m}" for m in modules]], ROOT, env, 300)
        if not ok:
            failures.append(f"python -m unittest {' '.join('tests.' + m for m in modules)}\n{out}")

    if any(p.startswith("frontend/src/") and p.endswith((".ts", ".tsx")) for p in changed):
        frontend = ROOT / "frontend"
        ok, out = run(["npx", "tsc", "--noEmit"], frontend, env, 180)
        if not ok:
            failures.append(f"npx tsc --noEmit (in frontend/)\n{out}")
        ok, out = run(["npx", "vitest", "run"], frontend, env, 180)
        if not ok:
            failures.append(f"npx vitest run (in frontend/)\n{out}")

    if failures:
        file.write_text(json.dumps(changed))  # check again after the fix
        print("Checks failed for the files changed in this turn. Fix them, or say why the failure "
              "is unrelated, before finishing:\n\n" + "\n\n".join(failures), file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "status":
        status()
    elif command in ("guard", "track", "check"):
        globals()[command](read_input())
    else:
        sys.exit(f"unknown command: {command!r}")
