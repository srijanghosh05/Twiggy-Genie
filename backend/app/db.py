"""Database engine and session helpers.

Neon Postgres suspends after ~5 minutes idle and wakes on the next connection, so
for Postgres the engine:
- retries opening a NEW connection on connection errors (install_connect_retry),
  with backoff. Only the connect is retried, never a statement, so a write can't
  run twice;
- pings pooled connections before use (pool_pre_ping) and recycles them before
  Neon's idle suspend, so a connection killed by a suspend is replaced (through the
  same retry) instead of failing the request;
- gives up on one attempt after db_connect_timeout_seconds.
SQLite (dev and tests) keeps the plain engine.
"""
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TypeVar

from sqlalchemy import create_engine, event, exc as sa_exc, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

log = logging.getLogger(__name__)
T = TypeVar("T")
_sleep = time.sleep  # the connect retry's sleep; tests replace it


class Base(DeclarativeBase):
    pass


def connect_with_retry(connect: Callable[[], T], *, attempts: int, backoff: float,
                       retry_on: type[BaseException] | tuple[type[BaseException], ...],
                       sleep: Callable[[float], None] = time.sleep) -> T:
    """Call connect(); on `retry_on`, wait backoff, 2×backoff, 4×backoff … and try again,
    up to `attempts` calls in all. Re-raises the last error; other errors are not retried."""
    for attempt in range(1, attempts + 1):
        try:
            return connect()
        except retry_on as e:
            if attempt == attempts:
                log.error("Database connection failed after %d attempts: %s", attempts, type(e).__name__)
                raise
            wait = backoff * 2 ** (attempt - 1)
            log.warning("Database connection attempt %d/%d failed (%s); retrying in %.1fs",
                        attempt, attempts, type(e).__name__, wait)
            sleep(wait)
    raise AssertionError("unreachable")


def install_connect_retry(engine: Engine, *, attempts: int, backoff: float) -> None:
    """Retry opening new DBAPI connections for this engine (do_connect fires only when
    the pool opens a connection, so statements are never retried)."""
    retry_on = engine.dialect.loaded_dbapi.OperationalError

    @event.listens_for(engine, "do_connect")
    def _connect(dialect, _conn_rec, cargs, cparams):
        return connect_with_retry(lambda: dialect.connect(*cargs, **cparams), attempts=attempts,
                                  backoff=backoff, retry_on=retry_on, sleep=lambda s: _sleep(s))


def _make_engine(url: str):
    kwargs = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        return create_engine(url, **kwargs)
    s = get_settings()
    kwargs["pool_recycle"] = s.db_pool_recycle_seconds
    kwargs["connect_args"] = {"connect_timeout": s.db_connect_timeout_seconds}
    engine = create_engine(url, **kwargs)
    install_connect_retry(engine, attempts=s.db_connect_attempts, backoff=s.db_connect_backoff_seconds)
    return engine


engine = _make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def is_db_unavailable(e: BaseException) -> bool:
    """A database we can't reach (asleep, waking, network), as opposed to a bug."""
    if isinstance(e, (sa_exc.OperationalError, sa_exc.InterfaceError, sa_exc.TimeoutError)):
        return True
    return isinstance(e, sa_exc.DBAPIError) and bool(e.connection_invalidated)


def init_db() -> None:
    from app import models  # noqa: F401  (registers tables)

    Base.metadata.create_all(engine)


def ping() -> None:
    """SELECT 1 on a pooled connection (through the connect retry). Raises if unreachable."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
