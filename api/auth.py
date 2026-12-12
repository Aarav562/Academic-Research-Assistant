"""Accounts and login sessions. The browser only ever holds a random token in an HttpOnly cookie."""
import hashlib
import hmac
import re
import secrets
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Deque, Dict

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.db import get_db
from api.models import AuthSession, User
from utils import config

router = APIRouter(prefix="/api/auth", tags=["auth"])

COOKIE = "ara_session"
SESSION_LIFETIME = timedelta(days=30)
_SCRYPT = {"n": 2 ** 15, "r": 8, "p": 3, "maxmem": 64 * 1024 * 1024}
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

MAX_ATTEMPTS, ATTEMPT_WINDOW = 10, 300  # failed logins per address and account, per 5 minutes
_failures: Dict[str, Deque[float]] = defaultdict(deque)


class Credentials(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT).hex()}"


def verify_password(password: str, stored: str) -> bool:
    salt, expected = stored.split("$")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **_SCRYPT)
    return hmac.compare_digest(actual, bytes.fromhex(expected))


_UNKNOWN_USER_HASH = hash_password(secrets.token_hex(16))


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _is_https(request: Request) -> bool:
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


def _start_session(db: Session, user: User, request: Request, response: Response) -> UserOut:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id, AuthSession.expires_at < now))
    db.add(AuthSession(token_hash=_hash_token(token), user_id=user.id, expires_at=now + SESSION_LIFETIME))
    db.commit()
    # SameSite=Lax keeps the cookie off cross-site POST, PATCH and DELETE requests.
    response.set_cookie(COOKIE, token, max_age=int(SESSION_LIFETIME.total_seconds()), httponly=True,
                        samesite="lax", secure=_is_https(request))
    return UserOut(id=user.id, email=user.email)


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE)
    if token:
        user = db.scalar(select(User).join(AuthSession, AuthSession.user_id == User.id).where(
            AuthSession.token_hash == _hash_token(token), AuthSession.expires_at > datetime.now(timezone.utc)))
        if user:
            return user
    raise HTTPException(401, "Please sign in.")


@router.get("/config")
def auth_config():
    return {"signup_allowed": config.ALLOW_SIGNUP}


@router.post("/signup", response_model=UserOut, status_code=201)
def signup(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    if not config.ALLOW_SIGNUP:
        raise HTTPException(403, "New accounts are turned off on this server.")
    email = body.email.strip().lower()
    if not _EMAIL.fullmatch(email):
        raise HTTPException(422, "Enter a valid email address.")
    if len(body.password) < 8:
        raise HTTPException(422, "Use a password with at least 8 characters.")
    user = User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "An account with this email already exists.")
    return _start_session(db, user, request, response)


@router.post("/login", response_model=UserOut)
def login(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    attempts = _failures[f"{request.client.host if request.client else ''}|{email}"]
    while attempts and attempts[0] < time.monotonic() - ATTEMPT_WINDOW:
        attempts.popleft()
    if len(attempts) >= MAX_ATTEMPTS:
        raise HTTPException(429, "Too many failed attempts. Wait a few minutes and try again.")

    user = db.scalar(select(User).where(User.email == email))
    # Checked even for unknown emails, so response times don't reveal which ones exist.
    if not verify_password(body.password, user.password_hash if user else _UNKNOWN_USER_HASH) or not user:
        attempts.append(time.monotonic())
        raise HTTPException(401, "Wrong email or password.")
    attempts.clear()
    return _start_session(db, user, request, response)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    if token := request.cookies.get(COOKIE):
        db.execute(delete(AuthSession).where(AuthSession.token_hash == _hash_token(token)))
        db.commit()
    response.delete_cookie(COOKIE)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return UserOut(id=user.id, email=user.email)
