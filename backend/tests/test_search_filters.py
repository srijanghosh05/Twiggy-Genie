"""Dish-aware restaurant search filters, and diet input aliases."""
import pytest
from sqlalchemy import select

from app import db as dbmod
from app.domain.eta import city_centre, haversine_km, travel_minutes
from app.domain.rules import normalize_diet
from app.models import Dish, Restaurant
from tests.test_catalog_cart_orders import code, h, make_user


def search(client, user, **params):
    r = client.get("/restaurants", headers=h(user), params={"limit": 100, **params})
    assert r.status_code == 200, r.text
    return r.json()


def dishes_by_id() -> dict[str, Dish]:
    with dbmod.SessionLocal() as s:
        return {d.id: d for d in s.scalars(select(Dish))}


def all_dishes(results):
    return [d for r in results for d in r["matching_dishes"]]


# ---------- result shape and ETA ----------

def test_result_shape_and_eta_per_dish(seeded_client):
    u = make_user(seeded_client)  # Bengaluru, city-centre coordinates
    rs = search(seeded_client, u)
    assert rs
    lat, lng = city_centre("Bengaluru")
    dishes = dishes_by_id()
    with dbmod.SessionLocal() as s:
        rest = {r.id: r for r in s.scalars(select(Restaurant))}
    for r in rs:
        md = r["matching_dishes"]
        assert 1 <= len(md) <= 5
        assert r["eta_minutes"] == md[0]["eta_minutes"] == min(d["eta_minutes"] for d in md)
        assert [d["eta_minutes"] for d in md] == sorted(d["eta_minutes"] for d in md)
        travel = travel_minutes(haversine_km(rest[r["id"]].lat, rest[r["id"]].lng, lat, lng))
        for d in md:
            assert d["eta_minutes"] == dishes[d["id"]].prep_minutes + travel
            assert d["safe_for_me"] is True
            assert set(d) == {"id", "name", "price", "spice_level", "veg_type", "eta_minutes", "safe_for_me",
                              "blocked_reasons"}
            assert d["blocked_reasons"] == []
        assert r["has_safe_match"] is True


@pytest.mark.parametrize("profile", [
    {}, {"diet": "veg", "allergens": ["peanuts"]}, {"diet": "jain"}, {"city": "Mumbai"},
])
def test_search_and_menu_agree_on_restaurant_eta(seeded_client, profile):
    u = make_user(seeded_client, **profile)
    rs = search(seeded_client, u)  # no dish filters: matching dishes = safe dishes
    assert rs
    for r in rs:
        menu = seeded_client.get(f"/restaurants/{r['id']}/menu", headers=h(u)).json()
        assert menu["restaurant"]["eta_minutes"] == r["eta_minutes"], r["id"]
        assert menu["restaurant"]["distance_km"] == r["distance_km"]
        menu_dishes = {d["id"]: d for d in menu["dishes"]}
        for d in r["matching_dishes"]:
            assert menu_dishes[d["id"]]["eta_minutes"] == d["eta_minutes"]
            assert menu_dishes[d["id"]]["safe_for_me"] is True


def _r001_setup(fastest_allergens, other_allergens):
    """Make R001's dishes deterministic: one clearly fastest dish, the rest slower."""
    with dbmod.SessionLocal() as s:
        r001 = s.get(Restaurant, "R001")
        dishes = sorted(r001.dishes, key=lambda d: d.id)
        fastest, others = dishes[0], dishes[1:]
        fastest.prep_minutes, fastest.veg_type, fastest.allergens = 5, "veg", fastest_allergens
        for i, d in enumerate(others):
            d.prep_minutes, d.veg_type, d.allergens = 20 + i, "veg", other_allergens
        s.commit()
        lat, lng = city_centre("Bengaluru")
        travel = travel_minutes(haversine_km(r001.lat, r001.lng, lat, lng))
        return fastest.id, travel, {d.id: d.prep_minutes for d in dishes}


def test_menu_dish_eta_and_fastest_safe_dish(seeded_client):
    fastest_id, travel, prep = _r001_setup(["peanut"], [])  # fastest dish is unsafe
    u = make_user(seeded_client, allergens=["peanuts"])
    menu = seeded_client.get("/restaurants/R001/menu", headers=h(u)).json()
    for d in menu["dishes"]:
        assert d["eta_minutes"] == prep[d["id"]] + travel
    assert {d["id"]: d["safe_for_me"] for d in menu["dishes"]}[fastest_id] is False
    assert menu["restaurant"]["eta_minutes"] == 20 + travel  # fastest SAFE dish, not 5 + travel
    r001 = next(r for r in search(seeded_client, u) if r["id"] == "R001")
    assert r001["eta_minutes"] == menu["restaurant"]["eta_minutes"]


def test_menu_eta_falls_back_to_fastest_dish_when_nothing_is_safe(seeded_client):
    _, travel, _ = _r001_setup(["peanut"], ["peanut"])  # every dish unsafe
    u = make_user(seeded_client, allergens=["peanuts"])
    menu = seeded_client.get("/restaurants/R001/menu", headers=h(u)).json()
    assert not any(d["safe_for_me"] for d in menu["dishes"])
    assert menu["restaurant"]["eta_minutes"] == 5 + travel
    assert "R001" not in [r["id"] for r in search(seeded_client, u)]  # nothing safe to offer


# ---------- each filter alone ----------

def test_veg_only(seeded_client):
    u = make_user(seeded_client)  # nonveg user, so unfiltered results include nonveg dishes
    assert any(d["veg_type"] != "veg" for d in all_dishes(search(seeded_client, u)))
    rs = search(seeded_client, u, veg_only="true")
    assert rs and all(d["veg_type"] == "veg" for d in all_dishes(rs))


def test_max_price_inclusive(seeded_client):
    u = make_user(seeded_client)
    rs = search(seeded_client, u, max_price=150)
    assert rs and all(d["price"] <= 150 for d in all_dishes(rs))
    assert all(r["from_price"] <= 150 for r in rs)
    exact = min(d["price"] for d in all_dishes(rs))
    assert search(seeded_client, u, max_price=exact)  # a dish priced exactly at the limit counts


def test_min_rating(seeded_client):
    u = make_user(seeded_client)
    rs = search(seeded_client, u, min_rating=4.5)
    assert rs and all(r["rating"] >= 4.5 for r in rs)
    assert len(rs) < len(search(seeded_client, u))


def test_max_eta_minutes(seeded_client):
    u = make_user(seeded_client)
    rs = search(seeded_client, u, max_eta_minutes=30)
    assert rs and all(r["eta_minutes"] <= 30 for r in rs)
    assert all(d["eta_minutes"] <= 30 for d in all_dishes(rs))


def test_min_spice(seeded_client):
    u = make_user(seeded_client)
    rs = search(seeded_client, u, min_spice=4)
    assert rs and all(d["spice_level"] >= 4 for d in all_dishes(rs))


@pytest.mark.parametrize("sort_by,key,reverse", [
    ("eta", "eta_minutes", False), ("rating", "rating", True),
    ("price", "from_price", False), ("distance", "distance_km", False),
])
def test_sort_by(seeded_client, sort_by, key, reverse):
    u = make_user(seeded_client)
    rs = search(seeded_client, u, sort_by=sort_by)
    values = [r[key] for r in rs]
    assert values == sorted(values, reverse=reverse)


def test_existing_filters_still_work(seeded_client):
    u = make_user(seeded_client)
    assert "R001" in [r["id"] for r in search(seeded_client, u, q="chaat hub 1")]
    by_cuisine = search(seeded_client, u, cuisine="SOUTH INDIAN")
    assert by_cuisine and all(r["cuisine"].lower() == "south indian" for r in by_cuisine)


# ---------- safety is always applied ----------

def test_never_lists_a_dish_with_the_users_allergen(seeded_client):
    u = make_user(seeded_client, allergens=["peanuts"])
    dishes = dishes_by_id()
    listed = all_dishes(search(seeded_client, u))
    assert listed and all("peanut" not in dishes[d["id"]].allergens for d in listed)


def test_jain_user_only_sees_jain_friendly_veg(seeded_client):
    u = make_user(seeded_client, diet="jain")
    dishes = dishes_by_id()
    listed = all_dishes(search(seeded_client, u))
    assert listed
    assert all(dishes[d["id"]].veg_type == "veg" and dishes[d["id"]].jain_friendly for d in listed)


# ---------- combined ----------

def test_spicy_veg_under_300_within_30_min_no_peanuts(seeded_client):
    """The brief's example: 'spicy under ₹300, arrives in 30 minutes, no peanuts, I'm vegetarian'."""
    u = make_user(seeded_client, diet="veg", allergens=["peanuts"], city="Bengaluru")
    rs = search(seeded_client, u, veg_only="true", min_spice=3, max_price=300, max_eta_minutes=30)

    dishes = dishes_by_id()
    for d in all_dishes(rs):
        full = dishes[d["id"]]
        assert full.veg_type == "veg" and full.spice_level >= 3 and full.price <= 300
        assert "peanut" not in full.allergens and d["eta_minutes"] <= 30
    assert all(r["is_open"] and r["city"] == "Bengaluru" for r in rs)

    # Brute force over the whole dataset, written independently of the search code
    lat, lng = city_centre("Bengaluru")
    expected = set()
    with dbmod.SessionLocal() as s:
        for d in s.scalars(select(Dish).join(Restaurant)):
            r = d.restaurant
            eta = d.prep_minutes + travel_minutes(haversine_km(r.lat, r.lng, lat, lng))
            if (r.city == "Bengaluru" and r.is_open and d.veg_type == "veg" and d.spice_level >= 3
                    and d.price <= 300 and "peanut" not in d.allergens and eta <= 30):
                expected.add((r.id, d.id))
    assert expected, "dataset should have at least one match"
    assert {(r["id"], d["id"]) for r in rs for d in r["matching_dishes"]} == expected


def test_closed_restaurants_excluded_by_default(seeded_client):
    u = make_user(seeded_client)
    with dbmod.SessionLocal() as s:
        closed = set(s.scalars(select(Restaurant.id).where(
            Restaurant.city == "Bengaluru", Restaurant.is_open.is_(False))))
    assert closed
    default_ids = {r["id"] for r in search(seeded_client, u)}
    assert not closed & default_ids
    assert closed <= {r["id"] for r in search(seeded_client, u, open_only="false")}


# ---------- bad filter values ----------

@pytest.mark.parametrize("params", [
    {"sort_by": "cheapest"}, {"max_price": -1}, {"min_rating": 6},
    {"max_eta_minutes": -5}, {"min_spice": 9},
])
def test_invalid_filter(seeded_client, params):
    u = make_user(seeded_client)
    r = seeded_client.get("/restaurants", headers=h(u), params=params)
    assert r.status_code == 422 and code(r) == "INVALID_FILTER"


# ---------- diet aliases ----------

@pytest.mark.parametrize("raw", ["non-veg", "Non Veg", "NONVEG", "  non   veg ", "nonveg"])
def test_nonveg_aliases_accepted(client, raw):
    r = client.post("/auth/signup", json={
        "email": "alias@example.com", "password": "password-123", "city": "Pune", "diet": raw,
    })
    assert r.status_code == 201, r.text
    assert r.json()["user"]["diet"] == "nonveg"


@pytest.mark.parametrize("raw", ["non-vegan", "non_veg_please", "meat"])
def test_unknown_diets_still_refused(client, raw):
    r = client.post("/auth/signup", json={
        "email": "alias@example.com", "password": "password-123", "city": "Pune", "diet": raw,
    })
    assert r.status_code == 422


def test_normalize_diet():
    assert normalize_diet("Non-Veg") == "nonveg"
    assert normalize_diet("VEG") == "veg"
    assert normalize_diet("jain ") == "jain"
    assert normalize_diet("vegan") == "vegan"  # unknown stays unknown; caller rejects it


# ---------- max_total / qty (whole-order budget) ----------

def _dish(dish_id):
    return dishes_by_id()[dish_id]


def _a_dish_priced(price, city="Bengaluru"):
    """An open veg, allergen-free dish at exactly this price whose name is unique enough to query."""
    with dbmod.SessionLocal() as s:
        for d in s.scalars(select(Dish).join(Restaurant).where(
                Dish.price == price, Dish.veg_type == "veg", Restaurant.city == city,
                Restaurant.is_open.is_(True)).order_by(Dish.id)):
            if not d.allergens:
                return d.id, d.name
    raise LookupError(price)


def _ids(results):
    return {d["id"] for d in all_dishes(results)}


def test_max_total_includes_delivery_fee(seeded_client):
    u = make_user(seeded_client, diet="veg", allergens=["peanuts"])
    dish_id, name = _a_dish_priced(272)
    # max_price is per dish: a ₹272 dish is "under 300"...
    assert dish_id in _ids(search(seeded_client, u, q=name, max_price=300))
    # ...but its order costs 272 + 30 = 302, so max_total=300 never returns it
    assert dish_id not in _ids(search(seeded_client, u, q=name, max_total=300))
    assert dish_id in _ids(search(seeded_client, u, q=name, max_total=302))   # inclusive
    for d in all_dishes(search(seeded_client, u, max_total=300)):
        assert d["price"] + 30 <= 300


def test_qty_halves_the_room(seeded_client):
    u = make_user(seeded_client, diet="veg", allergens=["peanuts"])
    dish_id, name = _a_dish_priced(272)
    assert dish_id in _ids(search(seeded_client, u, q=name, qty=2, max_total=574))      # 2*272 + 30
    assert dish_id not in _ids(search(seeded_client, u, q=name, qty=2, max_total=573))
    two = all_dishes(search(seeded_client, u, qty=2, max_total=500))
    assert two and all(d["price"] * 2 + 30 <= 500 for d in two)
    assert max(d["price"] for d in two) <= 235
    # qty alone (no max_total) changes nothing
    assert _ids(search(seeded_client, u, qty=5)) == _ids(search(seeded_client, u))


@pytest.mark.parametrize("params", [{"qty": 0}, {"qty": 21}, {"max_total": -1}])
def test_bad_budget_filters(seeded_client, params):
    u = make_user(seeded_client)
    r = seeded_client.get("/restaurants", headers=h(u), params=params)
    assert r.status_code == 422 and code(r) == "INVALID_FILTER"


# ---------- query matches dish names ----------

def _restaurants_serving(city, needle):
    with dbmod.SessionLocal() as s:
        return {d.restaurant_id for d in s.scalars(select(Dish).join(Restaurant).where(
            Restaurant.city == city, Restaurant.is_open.is_(True))) if needle in d.name.lower()}


def test_query_matches_dish_names(seeded_client):
    u = make_user(seeded_client, diet="veg", city="Hyderabad")
    rs = search(seeded_client, u, q="Paneer BIRYANI")
    assert rs and {r["id"] for r in rs} == _restaurants_serving("Hyderabad", "paneer biryani")
    for r in rs:
        assert r["matching_dishes"] and r["has_safe_match"]
        assert all("paneer biryani" in d["name"].lower() and d["safe_for_me"] for d in r["matching_dishes"])
        assert r["from_price"] == min(d["price"] for d in r["matching_dishes"]) or len(r["matching_dishes"]) == 5


def test_dish_query_shows_unsafe_dishes_marked_unsafe(seeded_client):
    u = make_user(seeded_client, diet="nonveg", allergens=["shellfish"], city="Chennai")
    rs = search(seeded_client, u, q="prawn curry")
    assert rs and {r["id"] for r in rs} == _restaurants_serving("Chennai", "prawn curry")
    for r in rs:
        assert r["has_safe_match"] is False
        for d in r["matching_dishes"]:
            assert "prawn curry" in d["name"].lower()
            assert d["safe_for_me"] is False and any("shellfish" in b.lower() for b in d["blocked_reasons"])
    # still refused when added
    dish_id = rs[0]["matching_dishes"][0]["id"]
    r = seeded_client.post("/cart/items", headers=h(u), json={"dish_id": dish_id, "qty": 1})
    assert r.status_code == 422 and code(r) == "ALLERGEN"


def test_dish_query_lists_safe_matches_first(seeded_client):
    # "masala" matches crab masala (unsafe here) and other masala dishes
    u = make_user(seeded_client, diet="nonveg", allergens=["shellfish"], city="Chennai")
    rs = search(seeded_client, u, q="masala")
    flags = [r["has_safe_match"] for r in rs]
    assert True in flags and flags == sorted(flags, reverse=True)
    for r in rs:
        safe = [d["safe_for_me"] for d in r["matching_dishes"]]
        assert safe == sorted(safe, reverse=True)


def test_restaurant_name_match_still_hides_unsafe_dishes(seeded_client):
    u = make_user(seeded_client, diet="veg", allergens=["peanuts"])
    rs = search(seeded_client, u, q="chaat hub 1")
    assert "R001" in [r["id"] for r in rs]
    assert all(d["safe_for_me"] for d in all_dishes(rs))


@pytest.mark.parametrize("q", ["%", "_", "100%", "\\"])
def test_query_wildcards_are_literal(seeded_client, q):
    u = make_user(seeded_client)
    assert search(seeded_client, u, q=q) == []
