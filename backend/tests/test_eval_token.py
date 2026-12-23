"""POST /api/eval/token: the organiser's contract."""
import pytest
from sqlalchemy import func, select

from app import db as dbmod
from app.domain.auth import decode_token
from app.domain.eta import city_centre
from app.models import User
from tests.conftest import TEST_SECRET


def post(client, **body):
    return client.post("/api/eval/token", json=body)


BASE = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}


def test_returns_exactly_a_token(client):
    r = post(client, **BASE)
    assert r.status_code == 200
    assert list(r.json()) == ["token"]
    assert decode_token(r.json()["token"], secret=TEST_SECRET)


def test_each_call_creates_a_fresh_user(client):
    t1, t2 = post(client, **BASE).json()["token"], post(client, **BASE).json()["token"]
    u1, u2 = decode_token(t1, secret=TEST_SECRET), decode_token(t2, secret=TEST_SECRET)
    assert u1 != u2
    with dbmod.SessionLocal() as s:
        assert s.scalar(select(func.count()).select_from(User).where(User.is_eval.is_(True))) == 2


def test_profile_stored_and_normalised(client):
    token = post(client, diet="Non-Veg", allergens=["Peanuts", "prawns", "kiwi", " "],
                 city="bangalore", budget=800).json()["token"]
    with dbmod.SessionLocal() as s:
        u = s.get(User, decode_token(token, secret=TEST_SECRET))
        assert u.diet == "nonveg"
        assert u.city == "Bengaluru"
        assert u.allergens == ["kiwi", "peanut", "shellfish"]  # aliases mapped, unknown kept
        assert u.default_budget == 800
        assert (u.lat, u.lng) == city_centre("Bengaluru")
        assert u.is_eval is True and u.email is None and u.password_hash is None


def test_defaults(client):
    token = post(client, diet="jain", city="Mumbai").json()["token"]
    with dbmod.SessionLocal() as s:
        u = s.get(User, decode_token(token, secret=TEST_SECRET))
        assert (u.allergens, u.default_budget) == ([], 500)


@pytest.mark.parametrize("override", [
    {"diet": "carnivore"}, {"city": "Atlantis"}, {"budget": 0}, {"budget": -5},
])
def test_bad_input_is_422(client, override):
    r = post(client, **{**BASE, **override})
    assert r.status_code == 422
    assert r.json()["detail"]  # a message saying what is wrong


def test_missing_diet_is_422(client):
    assert post(client, city="Pune").status_code == 422


def test_token_works_on_rest(client):
    token = post(client, **BASE).json()["token"]
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200 and r.json()["diet"] == "veg"
