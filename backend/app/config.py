"""App settings, read from environment variables or a .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_JWT_SECRET = "change-me-in-production"
MIN_JWT_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    # SQLite for local dev and tests; Neon Postgres URL in production
    # e.g. postgresql+psycopg://user:pass@host/db?sslmode=require
    database_url: str = f"sqlite:///{BACKEND_DIR / 'twiggy.db'}"
    # Postgres only (Neon suspends after ~5 min idle and takes 1-2 s to wake).
    # Opening a NEW connection is retried on connection errors; statements never are.
    # Worst case before a 503: attempts x timeout + backoff (0.5+1+2) = 4 x 5 + 3.5 = 23.5 s.
    db_connect_attempts: int = 4
    db_connect_backoff_seconds: float = 0.5   # doubles after each failed attempt
    db_connect_timeout_seconds: int = 5       # per attempt (libpq connect_timeout)
    db_pool_recycle_seconds: int = 240        # below Neon's idle suspend

    jwt_secret: str = DEFAULT_JWT_SECRET  # refused at startup; see check_secrets
    jwt_ttl_hours: int = 24 * 7

    data_dir: Path = BACKEND_DIR / "data"

    # Ordering rules
    high_value_threshold: int = 2000          # ₹; above this the user must confirm again
    confirmation_ttl_seconds: int = 300       # preview_order -> place_order window
    delivery_fee: int = 30                    # flat ₹ fee, kept simple
    max_item_qty: int = 20                    # per dish in the cart

    # Order status simulator: seconds spent in each stage before moving on
    sim_seconds_per_stage: int = 30

    # LLM (Genie agent) via Google's Gemini API. Env: GEMINI_API, GEMINI_MODEL.
    # Both empty by default; only app/llm checks them, when the client is used.
    gemini_api: str = ""
    gemini_model: str = ""
    # USD per million tokens, for the cost in Genie's `done` event and the M6 eval.
    gemini_input_price_per_mtok: float = 0.0
    gemini_output_price_per_mtok: float = 0.0

    # Genie agent loop
    genie_max_tool_calls: int = 12            # per user turn
    genie_turn_timeout_seconds: int = 90      # whole turn, all model and tool calls
    # GET /orders/{id}/events: each open stream polls the DB at this interval
    order_events_poll_seconds: float = 2.0
    order_events_heartbeat_seconds: float = 15.0
    genie_mcp_url: str = ""                   # empty: in-process /mcp; else a full URL

    cors_origins: str = "http://localhost:5173"

    # Host headers the MCP endpoint accepts (DNS-rebinding protection). Add the public
    # host on EC2, e.g. "twiggy.example.com,twiggy.example.com:*".
    mcp_allowed_hosts: str = "127.0.0.1:*,localhost:*,[::1]:*"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def check_secrets(settings: Settings) -> None:
    """Called from the FastAPI lifespan (not at import): refuse to start with a weak JWT secret."""
    secret = settings.jwt_secret
    if secret == DEFAULT_JWT_SECRET or len(secret) < MIN_JWT_SECRET_LENGTH:
        raise RuntimeError(
            f"JWT_SECRET is the built-in default or shorter than {MIN_JWT_SECRET_LENGTH} characters. "
            "Set a long random JWT_SECRET in backend/.env, e.g. "
            "python -c \"import secrets; print(secrets.token_urlsafe(48))\""
        )
