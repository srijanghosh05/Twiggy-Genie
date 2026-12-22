import shutil

import pytest
from fastapi.testclient import TestClient

from app import db as dbmod
from app.config import get_settings

TEST_SECRET = "test-secret-" + "x" * 40


def _use_engine(mp, path):
    engine = dbmod._make_engine(f"sqlite:///{path}")
    mp.setattr(dbmod, "engine", engine)
    mp.setattr(dbmod.SessionLocal, "kw", {**dbmod.SessionLocal.kw, "bind": engine})
    return engine


@pytest.fixture
def test_db(tmp_path, monkeypatch):
    """Point the app at a throwaway SQLite file, never the DB named in .env."""
    engine = _use_engine(monkeypatch, tmp_path / "test.db")
    dbmod.init_db()
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def seeded_template(tmp_path_factory):
    """Seed restaurants and dishes once per test run into a template SQLite file."""
    from app.seed import seed

    path = tmp_path_factory.mktemp("template") / "seeded.db"
    with pytest.MonkeyPatch.context() as mp:
        engine = _use_engine(mp, path)
        seed()
        engine.dispose()
    return path


@pytest.fixture
def seeded_db(seeded_template, tmp_path, monkeypatch):
    """A fresh copy of the seeded template for each test."""
    path = tmp_path / "test.db"
    shutil.copy(seeded_template, path)
    engine = _use_engine(monkeypatch, path)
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


@pytest.fixture
def seeded_client(seeded_db, settings_env):
    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c
