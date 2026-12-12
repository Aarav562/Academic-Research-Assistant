"""Postgres engine and the per-request session."""
import json
import re
from functools import lru_cache
from typing import Iterator

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from utils import config


class Base(DeclarativeBase):
    pass


class Text(sa.types.TypeDecorator):
    """TEXT without NUL characters. Postgres refuses them, and PDFs, web pages and browsers can contain them."""

    impl = sa.Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value.replace("\x00", "") if isinstance(value, str) else value


def _to_json(value) -> str:
    """The same for JSON, where NUL is written as \\u0000."""
    return re.sub(r"(?<!\\)((?:\\\\)*)\\u0000", r"\1", json.dumps(value))


def database_url() -> str:
    url = config.DATABASE_URL
    if not url:
        raise RuntimeError("DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    # Hosting providers hand out postgres:// URLs; SQLAlchemy needs the driver spelled out.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


@lru_cache(maxsize=1)
def get_engine():
    return sa.create_engine(database_url(), pool_pre_ping=True, json_serializer=_to_json)


@lru_cache(maxsize=1)
def _session_factory():
    return sessionmaker(get_engine(), expire_on_commit=False)


def new_session() -> Session:
    return _session_factory()()


def get_db() -> Iterator[Session]:
    with new_session() as db:
        yield db
