import pytest
from fastapi.testclient import TestClient

from app import db as dbmod
from app.config import get_settings

TEST_SECRET = "test-secret-" + "x" * 40


@pytest.fixture
def test_db(tmp_path, monkeypatch):
    """Point the app at a throwaway SQLite file, never the DB named in .env."""
    engine = dbmod._make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(dbmod, "engine", engine)
    monkeypatch.setattr(dbmod.SessionLocal, "kw", {**dbmod.SessionLocal.kw, "bind": engine})
    dbmod.init_db()
    yield engine
    engine.dispose()


@pytest.fixture
def settings_env(monkeypatch):
    """Set env vars for Settings and rebuild the cached instance; restored afterwards."""
    def _set(**env):
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        get_settings.cache_clear()
        return get_settings()

    _set(JWT_SECRET=TEST_SECRET)
    yield _set
    get_settings.cache_clear()


@pytest.fixture
def client(test_db, settings_env):
    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c
