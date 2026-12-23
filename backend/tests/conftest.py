import os
import shutil
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_SECRET = "test-secret-" + "x" * 40

# ---------- isolation from the developer's environment ----------
# Runs at import, before anything imports app.db (which builds its engine from Settings).
# Tests never read backend/.env and ignore any Settings variables exported in the shell,
# so a bad value there can't break pytest, and tests can never pick up a real database
# URL, API key or allowed-hosts list. The few values tests need are set explicitly here.
from app import config  # noqa: E402

config.Settings.model_config["env_file"] = None
for _name in list(os.environ):
    if _name.lower() in config.Settings.model_fields:
        del os.environ[_name]
_SCRATCH = Path(tempfile.mkdtemp(prefix="twiggy-tests-"))
TEST_ENV = {
    "DATABASE_URL": f"sqlite:///{(_SCRATCH / 'unused.db').as_posix()}",  # fixtures swap in their own DB
    "JWT_SECRET": TEST_SECRET,
    "GEMINI_API": "",
    "GEMINI_MODEL": "",
}
os.environ.update(TEST_ENV)
config.get_settings.cache_clear()

from app import db as dbmod  # noqa: E402
from app.config import get_settings  # noqa: E402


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
