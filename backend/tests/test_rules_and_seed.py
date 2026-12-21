import json

from sqlalchemy import func, select

from app.config import get_settings
from app.domain.eta import canonical_city, eta_minutes, haversine_km
from app.domain.rules import check_dish_for_user, diet_allows


def test_diet_matrix():
    assert diet_allows("nonveg", "nonveg", False)
    assert diet_allows("eggetarian", "egg", False)
    assert not diet_allows("eggetarian", "nonveg", False)
    assert diet_allows("veg", "veg", False)
    assert not diet_allows("veg", "egg", False)
    assert diet_allows("jain", "veg", True)
    assert not diet_allows("jain", "veg", False)
    assert not diet_allows("unknown", "veg", True)  # fail closed


def test_allergen_and_alias():
    v = check_dish_for_user(diet="nonveg", user_allergens=["Peanuts"], dish_name="Satay",
                            veg_type="nonveg", jain_friendly=False, dish_allergens=["peanut"])
    assert [x.code for x in v] == ["ALLERGEN"]


def test_egg_dish_blocks_egg_allergy_even_if_unlisted():
    v = check_dish_for_user(diet="nonveg", user_allergens=["egg"], dish_name="Omelette",
                            veg_type="egg", jain_friendly=False, dish_allergens=[])
    assert any(x.code == "ALLERGEN" for x in v)


def test_eta_and_city():
    assert canonical_city("bangalore") == "Bengaluru"
    d = haversine_km(12.9716, 77.5946, 13.0422, 77.6136)
    assert 7 < d < 9
    assert eta_minutes(10, d) > 10


def test_every_dataset_dish_classified_consistently():
    """No dish may pass the guardrail for a user allergic to one of its allergens."""
    dishes = json.loads((get_settings().data_dir / "dishes.json").read_text(encoding="utf-8"))
    for d in dishes:
        for a in d["allergens"]:
            v = check_dish_for_user(diet="nonveg", user_allergens=[a], dish_name=d["name"],
                                    veg_type=d["veg_type"], jain_friendly=d["jain_friendly"],
                                    dish_allergens=d["allergens"])
            assert v, d["id"]


def test_seed_loads_all(tmp_path, monkeypatch):
    from app import db as dbmod
    from app.models import Dish, Restaurant
    from app.seed import seed

    engine = dbmod._make_engine(f"sqlite:///{tmp_path/'t.db'}")
    monkeypatch.setattr(dbmod, "engine", engine)
    monkeypatch.setattr(dbmod.SessionLocal, "kw", {**dbmod.SessionLocal.kw, "bind": engine})
    assert seed() == (120, 3000)
    assert seed() == (120, 3000)  # idempotent
    with dbmod.SessionLocal() as s:
        assert s.scalar(select(func.count()).select_from(Restaurant)) == 120
        assert s.scalar(select(func.count()).select_from(Dish)) == 3000
        assert s.get(Dish, "D0001").name == "Mysore Masala Dosa"
