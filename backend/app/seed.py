"""Load restaurants and dishes from data/*.json. Safe to run repeatedly.

    python -m app.seed
"""
import json

from app.config import get_settings
from app.db import init_db, session_scope
from app.models import Dish, Restaurant


def seed() -> tuple[int, int]:
    data_dir = get_settings().data_dir
    restaurants = json.loads((data_dir / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((data_dir / "dishes.json").read_text(encoding="utf-8"))

    init_db()
    with session_scope() as db:
        for r in restaurants:
            db.merge(Restaurant(**r))  # ids kept exactly as given (tests use them)
        db.flush()
        for d in dishes:
            db.merge(Dish(**d))
    return len(restaurants), len(dishes)


if __name__ == "__main__":
    n_r, n_d = seed()
    print(f"Seeded {n_r} restaurants and {n_d} dishes")
