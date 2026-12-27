"""What each account has used: its daily question budget, and figures added up from the answers' traces.

Both are worked out from the messages table, so nothing extra is stored. A day starts at midnight UTC.
"""
import math
import statistics
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.models import Message, User
from utils import config

MAX_DAYS = 90


def _now() -> datetime:
    return datetime.now(timezone.utc)


def day_start(now: Optional[datetime] = None) -> datetime:
    now = now or _now()
    return now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


def questions_today(db: Session, user_id: uuid.UUID, now: Optional[datetime] = None) -> int:
    return db.scalar(select(func.count()).select_from(Message).where(
        Message.owner_id == user_id, Message.role == "user", Message.created_at >= day_start(now))) or 0


def budget(db: Session, user_id: uuid.UUID, now: Optional[datetime] = None) -> Dict[str, Any]:
    """How many questions this account has asked today, and how many it may still ask (None: no limit)."""
    limit = config.DAILY_QUESTION_LIMIT or None
    asked = questions_today(db, user_id, now)
    return {"limit": limit, "asked": asked, "left": None if limit is None else max(limit - asked, 0),
            "resets_at": (day_start(now) + timedelta(days=1)).isoformat()}


def spend(db: Session, user: User) -> None:
    """Refuse a question over today's limit. Call it in the transaction that stores the question.

    The account's row stays locked until that transaction ends, so two questions sent at once can't both
    take the last one left.
    """
    if not config.DAILY_QUESTION_LIMIT:
        return
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    if questions_today(db, user.id) >= config.DAILY_QUESTION_LIMIT:
        raise HTTPException(429, f"You have asked {config.DAILY_QUESTION_LIMIT} questions today, the most allowed "
                                 "in a day. You can ask again after midnight UTC.")


def _percentile(values: List[float], share: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(share * len(ordered)) - 1))]


def _fell_back(calls: List[Dict[str, Any]]) -> bool:
    """A model was busy, and another one answered after it."""
    for i, call in enumerate(calls):
        if call.get("error") == "ModelBusy" and any(
                c.get("model") != call.get("model") and not c.get("error") for c in calls[i + 1:]):
            return True
    return False


def summary(db: Session, user_id: uuid.UUID, days: int = 7, offset_minutes: int = 0,
            now: Optional[datetime] = None) -> Dict[str, Any]:
    """Figures for this account's answers of the last ``days`` days.

    ``offset_minutes`` is the reader's time zone, as minutes ahead of UTC, so that answers fall on the day
    the reader asked them.
    """
    days = min(max(days, 1), MAX_DAYS)
    zone = timezone(timedelta(minutes=max(-14 * 60, min(14 * 60, offset_minutes))))
    today = (now or _now()).astimezone(zone).date()
    first = today - timedelta(days=days - 1)
    since = datetime.combine(first, datetime.min.time(), zone)
    rows = db.execute(select(Message.created_at, Message.status, Message.error, Message.evidence, Message.checks,
                             Message.trace)
                      .where(Message.owner_id == user_id, Message.role == "assistant", Message.status != "pending",
                             Message.created_at >= since)
                      .order_by(Message.created_at)).all()

    by_day = {first + timedelta(days=n): {"answers": 0, "failed": 0, "seconds": [], "tokens": 0} for n in range(days)}
    seconds: List[float] = []
    steps: Dict[str, float] = defaultdict(float)
    models: Dict[str, Dict[str, int]] = defaultdict(lambda: {"calls": 0, "failed": 0, "tokens": 0})
    failures: Counter = Counter()
    evidence: Counter = Counter()
    checks = {"checked": 0, "flagged": 0, "unchecked": 0, "rewritten": 0}
    tokens_in = tokens_out = calls = waited_answers = fell_back = traced = 0
    waited = 0.0

    for created, status, error, kind, check, trace in rows:
        day = by_day.get(created.astimezone(zone).date())
        if day is not None:
            day["answers"] += 1
        if status == "failed":
            failures[(error or "Unknown error").split("\n")[0][:120]] += 1
            if day is not None:
                day["failed"] += 1
        elif kind:
            evidence[kind] += 1
        if check:
            checks["checked" if check.get("status") == "checked" else "unchecked"] += 1
            checks["flagged"] += bool(check.get("unsupported"))
            checks["rewritten"] += bool(check.get("rewritten"))
        if not trace:
            continue
        traced += 1
        if status == "complete":
            seconds.append(trace.get("seconds") or 0.0)
            if day is not None:
                day["seconds"].append(trace.get("seconds") or 0.0)
        used = (trace.get("tokens_in") or 0) + (trace.get("tokens_out") or 0)
        tokens_in, tokens_out = tokens_in + (trace.get("tokens_in") or 0), tokens_out + (trace.get("tokens_out") or 0)
        if day is not None:
            day["tokens"] += used
        calls += trace.get("model_calls") or 0
        if (trace.get("waited") or 0) >= 1:
            waited_answers += 1
            waited += trace["waited"]
        for step in trace.get("steps") or []:
            steps[step.get("name") or "?"] += step.get("seconds") or 0.0
        for call in trace.get("calls") or []:
            m = models[call.get("model") or "?"]
            m["calls"] += 1
            m["failed"] += bool(call.get("error"))
            m["tokens"] += (call.get("tokens_in") or 0) + (call.get("tokens_out") or 0)
        fell_back += _fell_back(trace.get("calls") or [])

    step_total = sum(steps.values()) or 1.0
    answers = len(rows)
    return {
        "days": days,
        "since": first.isoformat(),
        "answers": answers,
        "failed": sum(failures.values()),
        "traced": traced,
        "seconds": {"median": statistics.median(seconds) if seconds else None, "p90": _percentile(seconds, 0.9)},
        "tokens": {"in": tokens_in, "out": tokens_out, "per_answer": round((tokens_in + tokens_out) / traced) if traced else None},
        "model_calls": calls,
        "waited": {"answers": waited_answers, "seconds": round(waited, 1)},
        "fell_back": fell_back,
        "steps": [{"name": n, "seconds": round(s, 1), "share": round(s / step_total, 3)}
                  for n, s in sorted(steps.items(), key=lambda x: -x[1])],
        "models": [{"model": n, **m} for n, m in sorted(models.items(), key=lambda x: -x[1]["calls"])],
        "checks": checks,
        "evidence": dict(evidence),
        "failures": [{"reason": r, "count": c} for r, c in failures.most_common(5)],
        "by_day": [{"date": d.isoformat(), "answers": v["answers"], "failed": v["failed"], "tokens": v["tokens"],
                    "median_seconds": statistics.median(v["seconds"]) if v["seconds"] else None}
                   for d, v in by_day.items()],
        "budget": budget(db, user_id, now),
    }
