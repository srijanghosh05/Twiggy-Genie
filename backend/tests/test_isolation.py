"""Tests never read backend/.env or the shell's Settings variables (see conftest.py)."""
from app import db as dbmod
from app.config import BACKEND_DIR, Settings, get_settings


def test_settings_ignore_the_env_file():
    assert Settings.model_config["env_file"] is None
    s = get_settings()
    assert s.gemini_api == "" and s.gemini_model == ""
    assert s.database_url.startswith("sqlite:///") and "twiggy-tests-" in s.database_url
    assert s.mcp_allowed_hosts == Settings.model_fields["mcp_allowed_hosts"].default
    assert s.gemini_input_price_per_mtok == 0 and s.gemini_output_price_per_mtok == 0


def test_import_time_engine_is_not_the_real_database():
    url = dbmod.engine.url.render_as_string(hide_password=True)
    assert url.startswith("sqlite:///")
    assert str(BACKEND_DIR / "twiggy.db") not in url


def test_a_bad_env_file_would_be_ignored(tmp_path, monkeypatch):
    bad = tmp_path / ".env"
    bad.write_text("GEMINI_INPUT_PRICE_PER_MTOK=<not a number>\nDATABASE_URL=postgresql://real/db\n")
    monkeypatch.chdir(tmp_path)   # even a .env in the working directory is not read
    assert Settings().database_url.startswith("sqlite:///")
