"""PATCH /auth/me, and that a profile change made after a preview can't sneak an
unsafe order through (place_order re-checks every cart line)."""
import pytest
from sqlalchemy import select

from app import db as dbmod
from app.domain.eta import city_centre
from app.models import Order, User
from tests.mcp_util import error_code, ok, started
from tests.test_catalog_cart_orders import add, code, find_dish, h, make_user, order_count, place, preview


def me(client, u):
    r = client.get("/auth/me", headers=h(u))
    assert r.status_code == 200
    return r.json()


def patch(client, u, **body):
    return client.patch("/auth/me", headers=h(u), json=body)


def coords(uid):
    with dbmod.SessionLocal() as s:
        user = s.get(User, uid)
        return user.lat, user.lng


def test_patch_updates_and_returns_profile(seeded_client):
    u = make_user(seeded_client)
    r = patch(seeded_client, u, name="Asha", address="12 MG Road", diet="Non Veg",
              allergens=["Peanuts", "prawns", "dairy"], default_budget=750)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["name"] == "Asha" and body["address"] == "12 MG Road"
    assert body["diet"] == "nonveg"                                   # same alias as signup
    assert body["allergens"] == ["dairy", "peanut", "shellfish"]      # normalised, sorted
    assert body["default_budget"] == 750
    assert me(seeded_client, u) == body
    assert body["city"] == "Bengaluru"                                # untouched fields kept


def test_partial_patch_changes_only_sent_fields(seeded_client):
    u = make_user(seeded_client, diet="veg", allergens=["egg"])
    before = me(seeded_client, u)
    assert patch(seeded_client, u, default_budget=300).status_code == 200
    after = me(seeded_client, u)
    assert after == {**before, "default_budget": 300}
    assert patch(seeded_client, u, allergens=[]).json()["allergens"] == []


def test_city_change_moves_to_new_city_centre(seeded_client):
    u = make_user(seeded_client)
    assert patch(seeded_client, u, city="mumbai").json()["city"] == "Mumbai"
    assert coords(u["uid"]) == pytest.approx(city_centre("Mumbai"))
    assert patch(seeded_client, u, city="Pune", lat=18.6, lng=73.9).status_code == 200
    assert coords(u["uid"]) == pytest.approx((18.6, 73.9))
    assert patch(seeded_client, u, lat=None, lng=None).status_code == 200   # back to the centre
    assert coords(u["uid"]) == pytest.approx(city_centre("Pune"))


@pytest.mark.parametrize("body,field", [
    ({"diet": "carnivore"}, "diet"),
    ({"allergens": ["sesame"]}, "allergens"),
    ({"city": "Atlantis"}, "city"),
    ({"default_budget": 0}, "default_budget"),
    ({"name": ""}, "name"),
    ({"name": None}, "name"),
    ({"address": "x" * 256}, "address"),
    ({"lat": 12.9}, None),                  # lat without lng
    ({"lat": 95, "lng": 77}, "lat"),
    ({"email": "new@example.com"}, "email"),  # not editable here
    ({"password": "new-password-1"}, "password"),
])
def test_patch_validation_matches_signup(seeded_client, body, field):
    u = make_user(seeded_client)
    before = me(seeded_client, u)
    r = patch(seeded_client, u, **body)
    assert r.status_code == 422, r.text
    if field:
        assert any(e["loc"][-1] == field for e in r.json()["detail"]), r.json()
    assert me(seeded_client, u) == before


def test_patch_needs_a_token(seeded_client):
    assert seeded_client.patch("/auth/me", json={"name": "x"}).status_code == 401


# ---------- profile change after preview ----------

def _peanut_dish():
    return find_dish(lambda d, r: r.is_open and d.veg_type == "veg" and d.allergens == ["peanut"])


def test_allergen_added_after_preview_blocks_the_order(seeded_client):
    u = make_user(seeded_client, diet="veg")
    d = _peanut_dish()
    assert add(seeded_client, u, d.id).status_code == 200
    conf = preview(seeded_client, u)["confirmation_id"]
    assert patch(seeded_client, u, allergens=["peanut"]).status_code == 200
    r = place(seeded_client, u, conf)
    assert r.status_code == 422 and code(r) == "ALLERGEN"
    assert order_count() == 0


def test_diet_tightened_after_preview_blocks_the_order(seeded_client):
    u = make_user(seeded_client, diet="nonveg")
    d = find_dish(lambda d, r: r.is_open and d.veg_type == "nonveg" and not d.allergens)
    add(seeded_client, u, d.id)
    conf = preview(seeded_client, u)["confirmation_id"]
    patch(seeded_client, u, diet="veg")
    r = place(seeded_client, u, conf)
    assert r.status_code == 422 and code(r) == "DIET" and order_count() == 0


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_allergen_added_after_preview_blocks_the_order_over_mcp(seeded_db, settings_env):
    from app.main import create_app
    app = create_app()
    d = _peanut_dish()
    async with started(app) as harness:
        token = await harness.token(diet="veg", allergens=[])
        async with harness.session(token) as s:
            ok(await s.call_tool("add_to_cart", {"dish_id": d.id}))
            conf = ok(await s.call_tool("preview_order", {}))["confirmation_id"]
            async with harness.http(token) as http:
                r = await http.patch("/auth/me", json={"allergens": ["peanuts"]})
                assert r.status_code == 200, r.text
            res = await s.call_tool("place_order", {"confirmation_id": conf})
            assert error_code(res) == "ALLERGEN"
    with dbmod.SessionLocal() as db:
        assert db.scalars(select(Order)).first() is None
