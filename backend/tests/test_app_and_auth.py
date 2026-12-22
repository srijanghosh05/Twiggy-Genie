from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.domain.auth import (
    InvalidToken,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)
from tests.conftest import TEST_SECRET

SIGNUP = {
    "email": "Asha@Example.com",
    "password": "correct-horse-1",
    "city": "bangalore",
    "diet": "veg",
    "allergens": ["Peanuts", "milk"],
}


def signup(client, **overrides):
    return client.post("/auth/signup", json={**SIGNUP, **overrides})


# ---------- app ----------

def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_cors_allows_configured_origins_only(test_db, settings_env):
    from app.main import create_app

    settings_env(CORS_ORIGINS="http://a.test, http://b.test")
    c = TestClient(create_app())
    preflight = {"Access-Control-Request-Method": "POST"}

    ok = c.options("/auth/login", headers={"Origin": "http://b.test", **preflight})
    assert ok.headers.get("access-control-allow-origin") == "http://b.test"

    bad = c.options("/auth/login", headers={"Origin": "http://evil.test", **preflight})
    assert "access-control-allow-origin" not in bad.headers


# ---------- domain/auth ----------

def test_password_hash_roundtrip():
    h = hash_password("s3cret-pass")
    assert h != "s3cret-pass"
    assert verify_password("s3cret-pass", h)
    assert not verify_password("wrong-pass", h)
    assert not verify_password("s3cret-pass", "not-a-bcrypt-hash")


def test_token_roundtrip_and_rejections():
    t = create_token("u1", secret=TEST_SECRET, ttl_hours=1)
    assert decode_token(t, secret=TEST_SECRET) == "u1"

    with pytest.raises(InvalidToken):
        decode_token(t, secret=TEST_SECRET + "-other")  # wrong key
    past = datetime.now(timezone.utc) - timedelta(hours=2)
    with pytest.raises(InvalidToken):
        decode_token(create_token("u1", secret=TEST_SECRET, ttl_hours=1, now=past), secret=TEST_SECRET)
    with pytest.raises(InvalidToken):
        decode_token(t[:-3] + "abc", secret=TEST_SECRET)  # tampered signature


def test_alg_none_token_rejected():
    import jwt

    forged = jwt.encode({"sub": "u1", "exp": 9999999999}, key=None, algorithm="none")
    with pytest.raises(InvalidToken):
        decode_token(forged, secret=TEST_SECRET)


# ---------- signup ----------

def test_signup_returns_token_and_normalised_profile(client):
    r = signup(client)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["token_type"] == "bearer"
    assert decode_token(body["access_token"], secret=TEST_SECRET) == body["user"]["id"]
    u = body["user"]
    assert u["email"] == "asha@example.com"
    assert u["city"] == "Bengaluru"
    assert u["diet"] == "veg"
    assert u["allergens"] == ["dairy", "peanut"]
    assert "password" not in r.text and "password_hash" not in r.text


def test_signup_stores_hash_and_city_centre_coords(client):
    from app import db as dbmod
    from app.models import User

    uid = signup(client).json()["user"]["id"]
    with dbmod.SessionLocal() as s:
        user = s.get(User, uid)
        assert user.password_hash != SIGNUP["password"]
        assert verify_password(SIGNUP["password"], user.password_hash)
        assert (user.lat, user.lng) == (12.9716, 77.5946)


def test_signup_duplicate_email_case_insensitive(client):
    assert signup(client).status_code == 201
    r = signup(client, email="ASHA@example.COM")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "EMAIL_TAKEN"


@pytest.mark.parametrize("override", [
    {"email": "not-an-email"},
    {"password": "short"},
    {"password": "x" * 73},              # over bcrypt's 72-byte limit
    {"diet": "carnivore"},               # unknown diet: refuse, don't guess
    {"city": "Atlantis"},
    {"allergens": ["kryptonite"]},       # unknown allergen would fail open
    {"lat": 12.9},                       # lat without lng
    {"default_budget": 0},
])
def test_signup_rejects_bad_input(client, override):
    assert signup(client, **override).status_code == 422


def test_signup_missing_required_profile(client):
    body = {k: v for k, v in SIGNUP.items() if k != "diet"}
    assert client.post("/auth/signup", json=body).status_code == 422


# ---------- login ----------

def test_login_success(client):
    uid = signup(client).json()["user"]["id"]
    r = client.post("/auth/login", json={"email": "  ASHA@example.com ", "password": SIGNUP["password"]})
    assert r.status_code == 200, r.text
    assert decode_token(r.json()["access_token"], secret=TEST_SECRET) == uid


def test_login_wrong_password_and_unknown_email_look_the_same(client):
    signup(client)
    wrong = client.post("/auth/login", json={"email": SIGNUP["email"], "password": "nope-nope-1"})
    unknown = client.post("/auth/login", json={"email": "nobody@example.com", "password": "nope-nope-1"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert wrong.headers["www-authenticate"] == unknown.headers["www-authenticate"] == "Bearer"


def test_login_rejects_user_without_password(client):
    """Eval/token users have no password_hash and must not be able to log in with one."""
    from app import db as dbmod
    from app.models import User

    with dbmod.SessionLocal() as s:
        s.add(User(email="eval@example.com", password_hash=None, city="Mumbai",
                   lat=19.0, lng=72.8, diet="nonveg", allergens=[]))
        s.commit()
    r = client.post("/auth/login", json={"email": "eval@example.com", "password": "anything-1"})
    assert r.status_code == 401


# ---------- current user ----------

def test_me_with_token(client):
    tok = signup(client).json()["access_token"]
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200
    assert r.json()["email"] == "asha@example.com"


@pytest.mark.parametrize("header", [
    None,
    "Bearer garbage",
    "Basic dXNlcjpwYXNz",
])
def test_me_rejects_missing_or_bad_token(client, header):
    headers = {"Authorization": header} if header else {}
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_me_rejects_token_signed_with_other_secret(client):
    uid = signup(client).json()["user"]["id"]
    forged = create_token(uid, secret="attacker-" + "y" * 40, ttl_hours=1)
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_me_rejects_token_for_deleted_user(client):
    tok = create_token("no-such-user", secret=TEST_SECRET, ttl_hours=1)
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401


# ---------- domain functions directly (what MCP tools will call) ----------

def test_domain_signup_and_authenticate(test_db, settings_env):
    from app import db as dbmod
    from app.domain import auth
    from app.domain.errors import DomainError

    with dbmod.SessionLocal() as s:
        user = auth.signup(s, email="d@example.com", password="pass-word-1", name="D",
                           city="Mumbai", diet="jain", allergens=["dairy"])
        assert (user.lat, user.lng) == (19.0760, 72.8777)
        assert decode_token(auth.issue_token(user), secret=TEST_SECRET) == user.id

        assert auth.authenticate(s, "d@example.com", "pass-word-1").id == user.id
        with pytest.raises(DomainError) as e:
            auth.authenticate(s, "d@example.com", "wrong-pass-1")
        assert e.value.code == "INVALID_CREDENTIALS"
        with pytest.raises(DomainError) as e:
            auth.signup(s, email="d@example.com", password="pass-word-2", name="D2",
                        city="Mumbai", diet="veg", allergens=[])
        assert e.value.code == "EMAIL_TAKEN"
