"""Neon cold starts: connect retry, DB_UNAVAILABLE / INTERNAL errors, /health/db, MCP.

No real Postgres: each test uses a SQLite engine with the same install_connect_retry
production uses, and makes new connections fail by patching that engine's
dialect.connect to raise sqlite3.OperationalError (what the retry listens for on
SQLite; psycopg.OperationalError on Postgres)."""
import logging
import sqlite3

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, exc as sa_exc, func, select

from app import db as dbmod
from app.domain import auth, cart
from app.models import User
from tests.mcp_util import error_code, ok, started

EVAL_BODY = {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}


class FlakyConnect:
    """Wraps dialect.connect: the next `fail` new connections raise, as Neon does while waking."""

    def __init__(self, engine):
        self.engine = engine
        self.real = engine.dialect.connect
        self.fail = 0
        self.calls = 0

    def __call__(self, *args, **kwargs):
        self.calls += 1
        if self.fail > 0:
            self.fail -= 1
            raise sqlite3.OperationalError("the database system is starting up")
        return self.real(*args, **kwargs)

    def down(self, failures: int = 10**6) -> None:
        """Drop pooled connections (as a Neon suspend does) and fail the next connects."""
        self.engine.dispose()
        self.fail, self.calls = failures, 0

    def up(self) -> None:
        self.fail = 0


def _retrying_engine(mp, path):
    engine = dbmod._make_engine(f"sqlite:///{path}")
    dbmod.install_connect_retry(engine, attempts=4, backoff=0.5)
    mp.setattr(dbmod, "engine", engine)
    mp.setattr(dbmod.SessionLocal, "kw", {**dbmod.SessionLocal.kw, "bind": engine})
    flaky = FlakyConnect(engine)
    mp.setattr(engine.dialect, "connect", flaky)
    return engine, flaky


@pytest.fixture
def sleeps(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(dbmod, "_sleep", waits.append)
    return waits


@pytest.fixture
def flaky(tmp_path, monkeypatch, sleeps, settings_env):
    engine, f = _retrying_engine(monkeypatch, tmp_path / "test.db")
    dbmod.init_db()
    yield f
    engine.dispose()


@pytest.fixture
def api(flaky):
    from app.main import create_app

    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def user_count() -> int:
    with dbmod.SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(User))


# ---------- connect_with_retry ----------

def test_connect_with_retry_backs_off_and_returns():
    waits, calls = [], []

    def connect():
        calls.append(1)
        if len(calls) < 3:
            raise ConnectionError("waking")
        return "conn"

    assert dbmod.connect_with_retry(connect, attempts=4, backoff=0.5, retry_on=ConnectionError,
                                    sleep=waits.append) == "conn"
    assert waits == [0.5, 1.0]


def test_connect_with_retry_reraises_last_error_after_all_attempts():
    waits = []

    def connect():
        raise ConnectionError("still asleep")

    with pytest.raises(ConnectionError):
        dbmod.connect_with_retry(connect, attempts=4, backoff=0.5, retry_on=ConnectionError, sleep=waits.append)
    assert waits == [0.5, 1.0, 2.0]   # 4 attempts, 3 waits


def test_connect_with_retry_does_not_retry_other_errors():
    calls = []

    def connect():
        calls.append(1)
        raise ValueError("bad config")

    with pytest.raises(ValueError):
        dbmod.connect_with_retry(connect, attempts=4, backoff=0.5, retry_on=ConnectionError, sleep=lambda s: None)
    assert len(calls) == 1


# ---------- engine settings ----------

def test_postgres_engine_gets_timeout_recycle_and_retry(monkeypatch, settings_env):
    seen = {}

    def fake_create_engine(url, **kwargs):
        seen.update(kwargs)
        return create_engine("sqlite://")   # stands in; nothing connects to Postgres

    monkeypatch.setattr(dbmod, "create_engine", fake_create_engine)
    engine = dbmod._make_engine("postgresql+psycopg://u:p@example.invalid/db")
    assert seen == {"pool_pre_ping": True, "pool_recycle": 240, "connect_args": {"connect_timeout": 5}}
    assert len(engine.dialect.dispatch.do_connect) == 1


def test_sqlite_engine_is_unchanged(monkeypatch):
    seen = {}

    def fake_create_engine(url, **kwargs):
        seen.update(kwargs)
        return create_engine("sqlite://")

    monkeypatch.setattr(dbmod, "create_engine", fake_create_engine)
    engine = dbmod._make_engine("sqlite:///x.db")
    assert seen == {"pool_pre_ping": True, "connect_args": {"check_same_thread": False}}
    assert len(engine.dialect.dispatch.do_connect) == 0


# ---------- REST ----------

def test_eval_token_survives_a_failed_first_connection(api, flaky, sleeps):
    flaky.down(failures=1)
    r = api.post("/api/eval/token", json=EVAL_BODY)
    assert r.status_code == 200 and r.json()["token"]
    assert flaky.calls == 2 and sleeps == [0.5]


def test_eval_token_returns_503_when_the_database_stays_down(api, flaky, sleeps):
    flaky.down()
    r = api.post("/api/eval/token", json=EVAL_BODY)
    assert r.status_code == 503
    assert r.json() == {"error": {"code": "DB_UNAVAILABLE",
                                  "message": "The database is waking up or unreachable. Retry in a few seconds."}}
    assert r.headers["Retry-After"] == "5"
    assert flaky.calls == 4 and sleeps == [0.5, 1.0, 2.0]
    flaky.up()
    assert api.post("/api/eval/token", json=EVAL_BODY).status_code == 200


def test_a_write_that_ran_is_never_retried(api, flaky):
    """The connection drops right after INSERT INTO users ran: the request fails with
    503, the INSERT ran exactly once, and no reconnect-and-replay happened."""
    inserts = []

    def drop_after_insert(conn, cursor, statement, params, context, executemany):
        if statement.startswith("INSERT INTO users"):
            inserts.append(statement)
            raise sa_exc.OperationalError(statement, params, sqlite3.OperationalError("server closed the connection"))

    event.listen(dbmod.engine, "after_cursor_execute", drop_after_insert)
    flaky.calls = 0
    try:
        r = api.post("/api/eval/token", json=EVAL_BODY)
    finally:
        event.remove(dbmod.engine, "after_cursor_execute", drop_after_insert)
    assert r.status_code == 503 and r.json()["error"]["code"] == "DB_UNAVAILABLE"
    assert len(inserts) == 1
    assert flaky.calls <= 1          # at most the request's own connection, never a replay
    assert user_count() == 0         # rolled back, not written twice (or at all)


def test_unexpected_error_is_500_internal_without_details(api, monkeypatch, caplog):
    def boom(*a, **k):
        raise RuntimeError("secret detail: /srv/app/password.txt")

    monkeypatch.setattr(auth, "create_eval_user", boom)
    with caplog.at_level(logging.ERROR, logger="app.main"):
        r = api.post("/api/eval/token", json=EVAL_BODY)
    assert r.status_code == 500
    assert r.json() == {"error": {"code": "INTERNAL", "message": "Something went wrong"}}
    assert "secret" not in r.text and "Traceback" not in r.text
    logged = [rec for rec in caplog.records if rec.name == "app.main" and rec.exc_info]
    assert logged and "secret detail" in str(logged[0].exc_info[1])


def test_non_connection_database_error_is_500_internal(api, monkeypatch):
    def integrity(*a, **k):
        raise sa_exc.IntegrityError("INSERT ...", {}, sqlite3.IntegrityError("UNIQUE constraint failed: users.email"))

    monkeypatch.setattr(auth, "create_eval_user", integrity)
    r = api.post("/api/eval/token", json=EVAL_BODY)
    assert r.status_code == 500 and r.json()["error"]["code"] == "INTERNAL"
    assert "UNIQUE" not in r.text


def test_domain_errors_keep_their_status(api):
    assert api.post("/api/eval/token", json={**EVAL_BODY, "diet": "carnivore"}).status_code == 422
    assert api.get("/auth/me").status_code == 401


# ---------- health ----------

def test_health_does_not_touch_the_database(api, flaky):
    flaky.down()
    assert api.get("/health").json() == {"status": "ok"}
    assert flaky.calls == 0


def test_health_db_ok_and_unavailable(api, flaky):
    r = api.get("/health/db")
    assert r.status_code == 200 and r.json() == {"status": "ok", "db": "ok"}
    flaky.down()
    r = api.get("/health/db")
    assert r.status_code == 503 and r.json() == {"status": "error", "db": "unavailable"}
    assert r.headers["Retry-After"] == "5" and flaky.calls == 4
    flaky.up()
    assert api.get("/health/db").status_code == 200


def test_health_db_wakes_a_sleeping_database(api, flaky, sleeps):
    flaky.down(failures=2)
    assert api.get("/health/db").status_code == 200
    assert sleeps == [0.5, 1.0]


# ---------- startup ----------

def test_server_starts_while_the_database_is_down(tmp_path, monkeypatch, sleeps, settings_env, caplog):
    from app.main import create_app

    engine, flaky = _retrying_engine(monkeypatch, tmp_path / "fresh.db")
    flaky.down()
    with caplog.at_level(logging.ERROR, logger="app.main"):
        with TestClient(create_app(), raise_server_exceptions=False) as c:
            assert any("starting anyway" in r.getMessage() for r in caplog.records)
            assert c.get("/health").status_code == 200
            assert c.get("/health/db").status_code == 503
            assert c.post("/api/eval/token", json=EVAL_BODY).status_code == 503
            flaky.up()
            assert c.get("/health/db").status_code == 200
    engine.dispose()


def test_startup_still_fails_on_errors_that_are_not_connection_errors(monkeypatch, test_db, settings_env):
    from app.main import create_app

    def broken():
        raise sa_exc.ArgumentError("bad schema")

    monkeypatch.setattr(dbmod, "init_db", broken)
    with pytest.raises(sa_exc.ArgumentError):
        with TestClient(create_app()):
            pass


def test_is_db_unavailable():
    op = sa_exc.OperationalError("SELECT 1", {}, sqlite3.OperationalError("x"))
    assert dbmod.is_db_unavailable(op)
    assert dbmod.is_db_unavailable(sa_exc.TimeoutError("pool"))
    dropped = sa_exc.DBAPIError("SELECT 1", {}, Exception("x"), connection_invalidated=True)
    assert dbmod.is_db_unavailable(dropped)
    assert not dbmod.is_db_unavailable(sa_exc.IntegrityError("INSERT", {}, sqlite3.IntegrityError("dup")))
    assert not dbmod.is_db_unavailable(RuntimeError("bug"))


# ---------- MCP ----------



@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def mcp_app(tmp_path, monkeypatch, sleeps, settings_env):

    from app.main import create_app
    from app.seed import seed

    engine, flaky = _retrying_engine(monkeypatch, tmp_path / "mcp.db")
    seed()
    yield create_app(), flaky
    engine.dispose()


@pytest.mark.anyio
async def test_mcp_tool_returns_db_unavailable_and_recovers(mcp_app):
    app, flaky = mcp_app
    async with started(app) as h:
        token = await h.token()
        async with h.session(token) as s:
            assert ok(await s.call_tool("view_cart", {}))["items"] == []
            flaky.down()
            result = await s.call_tool("view_cart", {})
            assert error_code(result) == "DB_UNAVAILABLE"
            assert "Traceback" not in result.content[0].text
            flaky.up()
            assert ok(await s.call_tool("view_cart", {}))["items"] == []   # same session still works


@pytest.mark.anyio
async def test_mcp_unexpected_error_is_internal_without_details(mcp_app, monkeypatch):
    app, _ = mcp_app

    def boom(*a, **k):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(cart, "get_cart", boom)
    async with started(app) as h:
        token = await h.token()
        async with h.session(token) as s:
            result = await s.call_tool("view_cart", {})
            assert error_code(result) == "INTERNAL"
            assert "secret" not in result.content[0].text
            assert error_code(await s.call_tool("view_cart", {})) == "INTERNAL"   # session not crashed
            assert ok(await s.call_tool("get_profile", {}))["diet"] == "nonveg"
