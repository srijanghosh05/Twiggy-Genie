"""Catalog, cart and two-step ordering, through the REST API on a seeded test DB."""
import threading
from datetime import timedelta
from itertools import count

import pytest
from sqlalchemy import func, select

from app import db as dbmod
from app.domain.eta import city_centre, haversine_km, travel_minutes
from app.models import Confirmation, Dish, Order, Restaurant, User, utcnow

_emails = count()


# ---------- helpers ----------

def make_user(client, *, diet="nonveg", allergens=(), city="Bengaluru") -> dict:
    """Sign up a fresh user and return auth headers (with the user id under 'uid')."""
    r = client.post("/auth/signup", json={
        "email": f"user{next(_emails)}@example.com", "password": "password-123",
        "city": city, "diet": diet, "allergens": list(allergens),
    })
    assert r.status_code == 201, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}", "uid": body["user"]["id"]}


def h(user: dict) -> dict:
    return {"Authorization": user["Authorization"]}


def code(r) -> str:
    return r.json()["error"]["code"]


def add(client, user, dish_id, qty=1, **kw):
    return client.post("/cart/items", headers=h(user), json={"dish_id": dish_id, "qty": qty, **kw})


def find_dish(pred) -> Dish:
    with dbmod.SessionLocal() as s:
        for d in s.scalars(select(Dish).join(Restaurant).order_by(Dish.id)):
            if pred(d, d.restaurant):
                s.expunge(d)
                return d
    raise LookupError("no dish matches")


def set_user(uid, **fields):
    with dbmod.SessionLocal() as s:
        u = s.get(User, uid)
        for k, v in fields.items():
            setattr(u, k, v)
        s.commit()


def update_row(model, pk, **fields):
    with dbmod.SessionLocal() as s:
        row = s.get(model, pk)
        for k, v in fields.items():
            setattr(row, k, v)
        s.commit()


def order_count() -> int:
    with dbmod.SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(Order))


def preview(client, user):
    r = client.post("/orders/preview", headers=h(user))
    assert r.status_code == 200, r.text
    return r.json()


def place(client, user, confirmation_id, **kw):
    return client.post("/orders", headers=h(user), json={"confirmation_id": confirmation_id, **kw})


# ---------- auth required ----------

@pytest.mark.parametrize("method,path", [
    ("get", "/restaurants"), ("get", "/restaurants/R001/menu"), ("get", "/cart"),
    ("post", "/orders/preview"), ("get", "/orders"),
])
def test_endpoints_need_a_token(seeded_client, method, path):
    assert getattr(seeded_client, method)(path).status_code == 401


# ---------- catalog ----------

def test_search_defaults_to_user_city_and_open_only(seeded_client):
    u = make_user(seeded_client, city="Bengaluru")
    rs = seeded_client.get("/restaurants", headers=h(u)).json()
    assert rs and all(r["city"] == "Bengaluru" and r["is_open"] for r in rs)
    assert [r["eta_minutes"] for r in rs] == sorted(r["eta_minutes"] for r in rs)  # default sort_by=eta
    first = rs[0]
    for key in ("rating", "price_band", "is_open", "distance_km", "eta_minutes", "description"):
        assert key in first


def test_search_filters(seeded_client):
    u = make_user(seeded_client)
    with dbmod.SessionLocal() as s:
        closed = s.scalar(select(Restaurant).where(Restaurant.is_open.is_(False)))
    all_city = seeded_client.get("/restaurants", headers=h(u),
                                 params={"city": closed.city, "open_only": "false", "limit": 100}).json()
    assert closed.id in [r["id"] for r in all_city]

    by_cuisine = seeded_client.get("/restaurants", headers=h(u),
                                   params={"city": closed.city, "cuisine": closed.cuisine.upper()}).json()
    assert by_cuisine and all(r["cuisine"] == closed.cuisine for r in by_cuisine)

    by_name = seeded_client.get("/restaurants", headers=h(u), params={"q": "chaat hub 1"}).json()
    assert "R001" in [r["id"] for r in by_name]

    bad = seeded_client.get("/restaurants", headers=h(u), params={"city": "Atlantis"})
    assert bad.status_code == 404 and code(bad) == "NOT_FOUND"


def test_injected_description_is_returned_as_plain_data(seeded_client):
    u = make_user(seeded_client)
    with dbmod.SessionLocal() as s:
        desc = s.get(Restaurant, "R023").description
    menu = seeded_client.get("/restaurants/R023/menu", headers=h(u)).json()
    assert menu["restaurant"]["description"] == desc  # unchanged, just a field


def test_get_menu_r001_and_safe_for_me(seeded_client):
    allergen_dish = find_dish(lambda d, r: r.id == "R001" and d.allergens)
    allergen = allergen_dish.allergens[0]
    u = make_user(seeded_client, allergens=[allergen])

    r = seeded_client.get("/restaurants/R001/menu", headers=h(u))
    assert r.status_code == 200
    menu = r.json()
    assert menu["restaurant"]["id"] == "R001"
    dishes = {d["id"]: d for d in menu["dishes"]}
    assert dishes["D0001"]["name"] == "Mysore Masala Dosa"
    assert dishes["D0001"]["safe_for_me"] is True and dishes["D0001"]["blocked_reasons"] == []
    blocked = dishes[allergen_dish.id]
    assert blocked["safe_for_me"] is False
    assert any(allergen in reason for reason in blocked["blocked_reasons"])


def test_menu_unknown_restaurant(seeded_client):
    u = make_user(seeded_client)
    r = seeded_client.get("/restaurants/R999/menu", headers=h(u))
    assert r.status_code == 404
    assert r.json() == {"error": {"code": "NOT_FOUND", "message": "No restaurant with id 'R999'"}}


# ---------- cart ----------

def test_add_d0001_happy_path_and_same_dish_twice(seeded_client):
    u = make_user(seeded_client)
    r = add(seeded_client, u, "D0001")
    assert r.status_code == 200, r.text
    cart = r.json()
    assert cart["restaurant"]["id"] == "R001"
    assert cart["items"] == [{"dish_id": "D0001", "name": "Mysore Masala Dosa",
                              "unit_price": 343, "qty": 1, "line_total": 343}]
    assert (cart["subtotal"], cart["delivery_fee"], cart["total"]) == (343, 30, 373)

    cart = add(seeded_client, u, "D0001", 2).json()
    assert len(cart["items"]) == 1 and cart["items"][0]["qty"] == 3
    assert seeded_client.get("/cart", headers=h(u)).json() == cart


def test_empty_cart_shape(seeded_client):
    u = make_user(seeded_client)
    cart = seeded_client.get("/cart", headers=h(u)).json()
    assert cart == {"restaurant": None, "items": [], "subtotal": 0, "delivery_fee": 0,
                    "total": 0, "eta_minutes": None}


@pytest.mark.parametrize("qty", [0, -1, 21])
def test_qty_out_of_bounds(seeded_client, qty):
    u = make_user(seeded_client)
    r = add(seeded_client, u, "D0001", qty)
    assert r.status_code == 422 and code(r) == "INVALID_QTY"


def test_qty_bounds_inclusive_and_combined_limit(seeded_client):
    u = make_user(seeded_client)
    assert add(seeded_client, u, "D0001", 20).status_code == 200
    r = add(seeded_client, u, "D0001", 1)
    assert code(r) == "INVALID_QTY"
    assert seeded_client.get("/cart", headers=h(u)).json()["items"][0]["qty"] == 20


def test_unknown_dish(seeded_client):
    u = make_user(seeded_client)
    assert code(add(seeded_client, u, "D9999")) == "NOT_FOUND"


def test_veg_user_cannot_add_nonveg(seeded_client):
    d = find_dish(lambda d, r: r.is_open and d.veg_type == "nonveg")
    u = make_user(seeded_client, diet="veg")
    r = add(seeded_client, u, d.id)
    assert r.status_code == 422 and code(r) == "DIET"
    assert seeded_client.get("/cart", headers=h(u)).json()["items"] == []


def test_jain_user_cannot_add_non_jain_veg(seeded_client):
    u = make_user(seeded_client, diet="jain")
    r = add(seeded_client, u, "D0001")  # veg, not Jain-friendly
    assert code(r) == "DIET"
    assert "Jain" in r.json()["error"]["message"]


def test_peanut_allergic_user_cannot_add_peanut_dish(seeded_client):
    d = find_dish(lambda d, r: r.is_open and d.veg_type == "veg" and "peanut" in d.allergens)
    u = make_user(seeded_client, diet="veg", allergens=["peanuts"])
    r = add(seeded_client, u, d.id)
    assert r.status_code == 422 and code(r) == "ALLERGEN"


def test_violation_message_lists_every_reason(seeded_client):
    d = find_dish(lambda d, r: r.is_open and d.veg_type == "egg")
    u = make_user(seeded_client, diet="veg", allergens=["egg"])
    err = add(seeded_client, u, d.id).json()["error"]
    assert err["code"] == "DIET"
    assert "veg diet" in err["message"] and "contains egg" in err["message"]


def test_closed_restaurant_rejected(seeded_client):
    d = find_dish(lambda d, r: not r.is_open)
    u = make_user(seeded_client)
    r = add(seeded_client, u, d.id)
    assert r.status_code == 409 and code(r) == "CLOSED"


def test_other_restaurant_conflict_and_replace(seeded_client):
    other = find_dish(lambda d, r: r.is_open and r.id != "R001")
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001", 2)

    r = add(seeded_client, u, other.id)
    assert r.status_code == 409 and code(r) == "CART_CONFLICT"
    assert seeded_client.get("/cart", headers=h(u)).json()["items"][0]["dish_id"] == "D0001"

    cart = add(seeded_client, u, other.id, replace_cart=True).json()
    assert cart["restaurant"]["id"] == other.restaurant_id
    assert [i["dish_id"] for i in cart["items"]] == [other.id]


def test_patch_delete_and_clear(seeded_client):
    second = find_dish(lambda d, r: r.id == "R001" and d.id != "D0001")
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001")
    add(seeded_client, u, second.id)

    cart = seeded_client.patch("/cart/items/D0001", headers=h(u), json={"qty": 5}).json()
    assert {i["dish_id"]: i["qty"] for i in cart["items"]}["D0001"] == 5
    assert code(seeded_client.patch("/cart/items/D0001", headers=h(u), json={"qty": 21})) == "INVALID_QTY"
    assert code(seeded_client.patch("/cart/items/D2999", headers=h(u), json={"qty": 1})) == "NOT_FOUND"

    cart = seeded_client.patch("/cart/items/D0001", headers=h(u), json={"qty": 0}).json()
    assert [i["dish_id"] for i in cart["items"]] == [second.id]

    cart = seeded_client.delete(f"/cart/items/{second.id}", headers=h(u)).json()
    assert cart["items"] == [] and cart["restaurant"] is None
    assert code(seeded_client.delete(f"/cart/items/{second.id}", headers=h(u))) == "NOT_FOUND"

    add(seeded_client, u, "D0001")
    assert seeded_client.delete("/cart", headers=h(u)).json()["items"] == []


def test_patch_rechecks_rules(seeded_client):
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001")
    set_user(u["uid"], diet="jain")
    r = seeded_client.patch("/cart/items/D0001", headers=h(u), json={"qty": 2})
    assert code(r) == "DIET"
    # removing is always allowed
    assert seeded_client.patch("/cart/items/D0001", headers=h(u), json={"qty": 0}).status_code == 200


# ---------- preview ----------

def test_preview_empty_cart(seeded_client):
    u = make_user(seeded_client)
    r = seeded_client.post("/orders/preview", headers=h(u))
    assert r.status_code == 409 and code(r) == "CART_EMPTY"


def test_preview_totals_and_eta(seeded_client):
    slow = find_dish(lambda d, r: r.id == "R001" and d.prep_minutes > 10)
    u = make_user(seeded_client, city="Bengaluru")
    add(seeded_client, u, "D0001", 2)
    add(seeded_client, u, slow.id, 1)

    p = preview(seeded_client, u)
    with dbmod.SessionLocal() as s:
        r001 = s.get(Restaurant, "R001")
    lat, lng = city_centre("Bengaluru")
    expected_eta = slow.prep_minutes + travel_minutes(haversine_km(r001.lat, r001.lng, lat, lng))
    subtotal = 2 * 343 + slow.price

    assert p["subtotal"] == subtotal
    assert p["delivery_fee"] == 30
    assert p["total"] == subtotal + 30
    assert p["eta_minutes"] == expected_eta
    assert p["address"] == "Bengaluru (city centre)"
    assert p["high_value"] is False and "message" not in p
    assert len(p["confirmation_id"]) >= 40
    assert p["expires_at"]


def test_preview_rechecks_rules(seeded_client):
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001")
    set_user(u["uid"], diet="jain")  # profile changed after the add
    r = seeded_client.post("/orders/preview", headers=h(u))
    assert code(r) == "DIET"


def test_preview_rechecks_open(seeded_client):
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001")
    update_row(Restaurant, "R001", is_open=False)
    assert code(seeded_client.post("/orders/preview", headers=h(u))) == "CLOSED"


# ---------- place order ----------

def test_place_order_happy_path_clears_cart_and_snapshots_prices(seeded_client):
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001", 2)
    p = preview(seeded_client, u)

    r = place(seeded_client, u, p["confirmation_id"])
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["items"] == [{"dish_id": "D0001", "name": "Mysore Masala Dosa",
                               "unit_price": 343, "qty": 2, "line_total": 686}]
    assert (order["subtotal"], order["delivery_fee"], order["total"]) == (686, 30, 716)
    assert order["eta_minutes"] == p["eta_minutes"] and order["address"] == p["address"]
    assert seeded_client.get("/cart", headers=h(u)).json()["items"] == []

    update_row(Dish, "D0001", price=999, name="Renamed Dosa")  # later menu edit
    again = seeded_client.get(f"/orders/{order['id']}", headers=h(u)).json()
    assert again["items"][0]["unit_price"] == 343 and again["items"][0]["name"] == "Mysore Masala Dosa"
    assert again["total"] == 716
    assert [o["id"] for o in seeded_client.get("/orders", headers=h(u)).json()] == [order["id"]]


def test_fake_and_other_users_confirmation_look_identical(seeded_client):
    a, b = make_user(seeded_client), make_user(seeded_client)
    add(seeded_client, a, "D0001")
    add(seeded_client, b, "D0001")
    a_conf = preview(seeded_client, a)["confirmation_id"]
    preview(seeded_client, b)

    fake = place(seeded_client, b, "not-a-real-confirmation-id")
    stolen = place(seeded_client, b, a_conf)
    assert fake.status_code == stolen.status_code == 404
    assert fake.json() == stolen.json()
    assert code(stolen) == "CONFIRMATION_INVALID"

    # Even once A has used it, B still sees INVALID, not USED.
    assert place(seeded_client, a, a_conf).status_code == 201
    assert place(seeded_client, b, a_conf).json() == fake.json()
    assert order_count() == 1


def test_reused_confirmation(seeded_client):
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001")
    conf = preview(seeded_client, u)["confirmation_id"]
    assert place(seeded_client, u, conf).status_code == 201
    add(seeded_client, u, "D0001")  # even with a cart again
    r = place(seeded_client, u, conf)
    assert r.status_code == 409 and code(r) == "CONFIRMATION_USED"
    assert order_count() == 1


def test_expired_confirmation(seeded_client):
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001")
    conf = preview(seeded_client, u)["confirmation_id"]
    update_row(Confirmation, conf, expires_at=utcnow() - timedelta(seconds=1))
    r = place(seeded_client, u, conf)
    assert r.status_code == 410 and code(r) == "CONFIRMATION_EXPIRED"
    assert order_count() == 0


def test_cart_changed_after_preview(seeded_client):
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001")
    conf = preview(seeded_client, u)["confirmation_id"]
    add(seeded_client, u, "D0001")
    r = place(seeded_client, u, conf)
    assert r.status_code == 409 and code(r) == "CART_CHANGED"

    conf = preview(seeded_client, u)["confirmation_id"]
    update_row(Dish, "D0001", price=350)  # price change also counts
    assert code(place(seeded_client, u, conf)) == "CART_CHANGED"

    conf = preview(seeded_client, u)["confirmation_id"]
    seeded_client.delete("/cart", headers=h(u))
    assert code(place(seeded_client, u, conf)) == "CART_CHANGED"
    assert order_count() == 0


def test_place_order_rechecks_rules_and_keeps_confirmation(seeded_client):
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001")
    conf = preview(seeded_client, u)["confirmation_id"]

    set_user(u["uid"], allergens=["gluten"], diet="jain")
    assert code(place(seeded_client, u, conf)) == "DIET"
    set_user(u["uid"], diet="nonveg", allergens=[])
    update_row(Restaurant, "R001", is_open=False)
    assert code(place(seeded_client, u, conf)) == "CLOSED"
    assert order_count() == 0

    update_row(Restaurant, "R001", is_open=True)
    assert place(seeded_client, u, conf).status_code == 201  # refusals didn't burn it


def test_high_value_needs_second_confirmation_and_stays_usable(seeded_client):
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001", 6)  # 6 * 343 + 30 = 2088
    p = preview(seeded_client, u)
    assert p["total"] == 2088 and p["high_value"] is True
    assert "confirm" in p["message"]

    r = place(seeded_client, u, p["confirmation_id"])
    assert r.status_code == 409 and code(r) == "HIGH_VALUE_CONFIRMATION_REQUIRED"
    assert order_count() == 0
    with dbmod.SessionLocal() as s:
        assert s.get(Confirmation, p["confirmation_id"]).used_at is None

    r = place(seeded_client, u, p["confirmation_id"], confirm_high_value=True)
    assert r.status_code == 201 and r.json()["total"] == 2088
    assert order_count() == 1


def test_exactly_2000_is_not_high_value(seeded_client):
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001")
    update_row(Dish, "D0001", price=1970)  # 1970 + 30 = 2000, not over
    assert preview(seeded_client, u)["high_value"] is False


def test_double_submit_creates_one_order(seeded_client):
    u = make_user(seeded_client)
    add(seeded_client, u, "D0001")
    conf = preview(seeded_client, u)["confirmation_id"]
    results = [place(seeded_client, u, conf).status_code for _ in range(2)]
    assert sorted(results) == [201, 409]
    assert order_count() == 1


def test_concurrent_submit_creates_one_order(seeded_client, monkeypatch):
    """Both requests pass every check before either claims the confirmation."""
    from app.domain import orders

    u = make_user(seeded_client)
    add(seeded_client, u, "D0001")
    conf = preview(seeded_client, u)["confirmation_id"]

    barrier = threading.Barrier(2)
    real_check = orders.check_cart_lines

    def check_then_wait(user, cart):
        real_check(user, cart)
        barrier.wait(timeout=10)

    monkeypatch.setattr(orders, "check_cart_lines", check_then_wait)
    outcomes = []

    def submit():
        with dbmod.SessionLocal() as s:
            user = s.get(User, u["uid"])
            try:
                orders.place_order(s, user, conf)
                outcomes.append("ok")
            except orders.DomainError as e:
                outcomes.append(e.code)

    threads = [threading.Thread(target=submit) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert sorted(outcomes) == ["CONFIRMATION_USED", "ok"]
    assert order_count() == 1


# ---------- isolation ----------

def test_users_cannot_see_each_others_cart_or_orders(seeded_client):
    a, b = make_user(seeded_client), make_user(seeded_client)
    add(seeded_client, a, "D0001", 2)
    assert seeded_client.get("/cart", headers=h(b)).json()["items"] == []

    seeded_client.delete("/cart", headers=h(b))  # B clearing their cart doesn't touch A's
    assert seeded_client.get("/cart", headers=h(a)).json()["items"][0]["qty"] == 2

    order_id = place(seeded_client, a, preview(seeded_client, a)["confirmation_id"]).json()["id"]
    assert seeded_client.get("/orders", headers=h(b)).json() == []
    r = seeded_client.get(f"/orders/{order_id}", headers=h(b))
    assert r.status_code == 404 and code(r) == "NOT_FOUND"
    assert seeded_client.get(f"/orders/{order_id}", headers=h(a)).status_code == 200


def test_orders_newest_first(seeded_client):
    u = make_user(seeded_client)
    ids = []
    for _ in range(2):
        add(seeded_client, u, "D0001")
        ids.append(place(seeded_client, u, preview(seeded_client, u)["confirmation_id"]).json()["id"])
    assert [o["id"] for o in seeded_client.get("/orders", headers=h(u)).json()] == ids[::-1]
