"""App settings, read from environment variables or a .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    # SQLite for local dev and tests; Neon Postgres URL in production
    # e.g. postgresql+psycopg://user:pass@host/db?sslmode=require
    database_url: str = f"sqlite:///{BACKEND_DIR / 'twiggy.db'}"

    jwt_secret: str = "change-me-in-production"
    jwt_ttl_hours: int = 24 * 7

    data_dir: Path = BACKEND_DIR / "data"

    # Ordering rules
    high_value_threshold: int = 2000          # ₹; above this the user must confirm again
    confirmation_ttl_seconds: int = 300       # preview_order -> place_order window
    delivery_fee: int = 30                    # flat ₹ fee, kept simple
    max_item_qty: int = 20                    # per dish in the cart

    # Order status simulator: seconds spent in each stage before moving on
    sim_seconds_per_stage: int = 30

    # LLM (Genie agent) via OpenRouter
    openrouter_api_key: str = ""
    openrouter_model: str = "google/gemini-2.5-flash"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    cors_origins: str = "http://localhost:5173"

    # Host headers the MCP endpoint accepts (DNS-rebinding protection). Add the public
    # host on EC2, e.g. "twiggy.example.com,twiggy.example.com:*".
    mcp_allowed_hosts: str = "127.0.0.1:*,localhost:*,[::1]:*"


@lru_cache
def get_settings() -> Settings:
    return Settings()
