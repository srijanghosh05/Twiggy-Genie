"""Cart creation race, computed order status, and cancellation. No sleeping: the
domain functions take `now`, and REST tests move placed_at back in the DB."""
import threading
from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import db as dbmod
from app.config import get_settings
from app.domain import cart as cartmod
from app.domain import orders
from app.domain.errors import DomainError
from app.models import Cart, Order, User, utcnow
from tests.test_catalog_cart_orders import add, code, h, make_user, place, preview, update_row


def cart_rows(uid) -> int:
    with dbmod.SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(Cart).where(Cart.user_id == uid))


def place_order_for(client, user) -> tuple[str, object]:
    """Place a small order; return (order_id, placed_at as aware UTC)."""
    add(client, user, "D0001")
    order_id = place(client, user, preview(client, user)["confirmation_id"]).json()["id"]
    with dbmod.SessionLocal() as s:
        return order_id, orders.as_utc(s.get(Order, order_id).placed_at)


def step() -> timedelta:
    return timedelta(seconds=get_settings().sim_seconds_per_stage)


# ---------- 1. cart creation race ----------

def test_first_add_race_is_retried(seeded_client, monkeypatch):
    """Our request read 'no cart', then a concurrent request created one before we committed."""
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001", 1)  # the concurrent request that won

    real_load = cartmod.load_cart
    calls = {"n": 0}

    def stale_first_read(db, user):
        calls["n"] += 1
        return None if calls["n"] == 1 else real_load(db, user)

    monkeypatch.setattr(cartmod, "load_cart", stale_first_read)
    r = add(seeded_client, u, "D0001", 2)
    assert r.status_code == 200, r.text  # was a 500 before the fix
    assert r.json()["items"][0]["qty"] == 3  # both adds counted
    assert cart_rows(u["uid"]) == 1


def test_race_retry_happens_only_once(seeded_client, monkeypatch):
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001", 1)
    monkeypatch.setattr(cartmod, "load_cart", lambda db, user: None)  # always stale
    with dbmod.SessionLocal() as s:
        with pytest.raises(IntegrityError):
            cartmod.add_item(s, s.get(User, u["uid"]), "D0001", 1)
    assert cart_rows(u["uid"]) == 1


def test_concurrent_first_adds_both_succeed(seeded_client, monkeypatch):
    """Two real threads both see no cart, then both try to create one."""
    u = make_user(seeded_client)
    barrier = threading.Barrier(2)
    first_read = threading.local()
    real_load = cartmod.load_cart

    def load_then_wait(db, user):
        cart = real_load(db, user)
        if not getattr(first_read, "done", False):
            first_read.done = True
            barrier.wait(timeout=10)
        return cart

    monkeypatch.setattr(cartmod, "load_cart", load_then_wait)
    outcomes = []

    def submit():
        with dbmod.SessionLocal() as s:
            try:
                cartmod.add_item(s, s.get(User, u["uid"]), "D0001", 1)
                outcomes.append("ok")
            except Exception as e:  # noqa: BLE001
                outcomes.append(type(e).__name__)

    threads = [threading.Thread(target=submit) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert outcomes == ["ok", "ok"]
    assert cart_rows(u["uid"]) == 1
    monkeypatch.setattr(cartmod, "load_cart", real_load)
    assert seeded_client.get("/cart", headers=h(u)).json()["items"][0]["qty"] == 2


# ---------- 2. computed status ----------

def test_status_moves_with_time(seeded_client):
    u = make_user(seeded_client)
    order_id, placed = place_order_for(seeded_client, u)
    one = step()
    cases = [
        (timedelta(0), "PLACED", 1),
        (one - timedelta(seconds=1), "PLACED", 1),
        (one, "ACCEPTED", 2),
        (2 * one, "PREPARING", 3),
        (3 * one, "OUT_FOR_DELIVERY", 4),
        (4 * one, "DELIVERED", 5),
        (100 * one, "DELIVERED", 5),           # stays delivered
        (-timedelta(minutes=5), "PLACED", 1),  # clock skew: never before placed
    ]
    with dbmod.SessionLocal() as s:
        user = s.get(User, u["uid"])
        for offset, status, n in cases:
            o = orders.get_order(s, user, order_id, now=placed + offset)
            assert o["status"] == status, offset
            assert [t["stage"] for t in o["timeline"]] == list(orders.STAGES[:n])
            assert [t["at"] for t in o["timeline"]] == [(placed + i * one).isoformat() for i in range(n)]


def test_new_order_response_includes_status(seeded_client):
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001")
    o = place(seeded_client, u, preview(seeded_client, u)["confirmation_id"]).json()
    assert o["status"] == "PLACED"
    assert o["timeline"] == [{"stage": "PLACED", "at": o["placed_at"]}]


def test_status_over_rest_follows_placed_at(seeded_client):
    u = make_user(seeded_client)
    order_id, placed = place_order_for(seeded_client, u)
    update_row(Order, order_id, placed_at=utcnow() - 3 * step() - timedelta(seconds=1))
    assert seeded_client.get(f"/orders/{order_id}", headers=h(u)).json()["status"] == "OUT_FOR_DELIVERY"
    assert seeded_client.get("/orders", headers=h(u)).json()[0]["status"] == "OUT_FOR_DELIVERY"


# ---------- 3. cancellation ----------

@pytest.mark.parametrize("offset_stages", [0, 1.5, 2.5])  # PLACED, ACCEPTED, PREPARING
def test_cancel_allowed_early(seeded_client, offset_stages):
    u = make_user(seeded_client)
    order_id, placed = place_order_for(seeded_client, u)
    at = placed + offset_stages * step()
    with dbmod.SessionLocal() as s:
        o = orders.cancel_order(s, s.get(User, u["uid"]), order_id, now=at)
    assert o["status"] == "CANCELLED"
    assert o["timeline"][-1] == {"stage": "CANCELLED", "at": at.isoformat()}
    with dbmod.SessionLocal() as s:
        assert orders.as_utc(s.get(Order, order_id).cancelled_at) == at


@pytest.mark.parametrize("offset_stages,status", [(3, "OUT_FOR_DELIVERY"), (4, "DELIVERED")])
def test_cancel_refused_once_out_for_delivery(seeded_client, offset_stages, status):
    u = make_user(seeded_client)
    order_id, placed = place_order_for(seeded_client, u)
    with dbmod.SessionLocal() as s:
        with pytest.raises(DomainError) as e:
            orders.cancel_order(s, s.get(User, u["uid"]), order_id, now=placed + offset_stages * step())
    assert e.value.code == "CANNOT_CANCEL" and e.value.http_status == 409
    assert status.replace("_", " ").lower() in e.value.message
    with dbmod.SessionLocal() as s:
        assert s.get(Order, order_id).cancelled_at is None


def test_cancel_over_rest(seeded_client):
    u = make_user(seeded_client)
    order_id, _ = place_order_for(seeded_client, u)
    r = seeded_client.post(f"/orders/{order_id}/cancel", headers=h(u))
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    assert seeded_client.get(f"/orders/{order_id}", headers=h(u)).json()["status"] == "CANCELLED"

    late_id, _ = place_order_for(seeded_client, u)
    update_row(Order, late_id, placed_at=utcnow() - 3 * step())
    r = seeded_client.post(f"/orders/{late_id}/cancel", headers=h(u))
    assert r.status_code == 409 and code(r) == "CANNOT_CANCEL"


def test_cancel_refused_for_another_users_order(seeded_client):
    a, b = make_user(seeded_client), make_user(seeded_client)
    order_id, _ = place_order_for(seeded_client, a)
    r = seeded_client.post(f"/orders/{order_id}/cancel", headers=h(b))
    assert r.status_code == 404 and code(r) == "NOT_FOUND"
    fake = seeded_client.post("/orders/no-such-order/cancel", headers=h(b))
    assert fake.status_code == 404 and code(fake) == "NOT_FOUND"
    assert seeded_client.get(f"/orders/{order_id}", headers=h(a)).json()["status"] == "PLACED"


def test_cancelled_order_stays_cancelled(seeded_client):
    u = make_user(seeded_client)
    order_id, placed = place_order_for(seeded_client, u)
    cancel_at = placed + 2.5 * step()  # during PREPARING
    with dbmod.SessionLocal() as s:
        user = s.get(User, u["uid"])
        orders.cancel_order(s, user, order_id, now=cancel_at)

        later = orders.get_order(s, user, order_id, now=placed + 100 * step())
        assert later["status"] == "CANCELLED"
        # timeline frozen at cancellation: never reaches OUT_FOR_DELIVERY
        assert [t["stage"] for t in later["timeline"]] == ["PLACED", "ACCEPTED", "PREPARING", "CANCELLED"]

        with pytest.raises(DomainError) as e:
            orders.cancel_order(s, user, order_id, now=cancel_at + timedelta(seconds=1))
        assert e.value.code == "CANNOT_CANCEL"
    r = seeded_client.post(f"/orders/{order_id}/cancel", headers=h(u))
    assert r.status_code == 409 and code(r) == "CANNOT_CANCEL"
