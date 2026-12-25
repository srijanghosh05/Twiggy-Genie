"""GET /orders/{id}/events: live order tracking over SSE."""
import json
import time

import pytest

from tests.test_catalog_cart_orders import add, find_dish, h, make_user, place, preview

STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def parse(lines):
    events, event, data = [], None, None
    for line in lines:
        if line.startswith("event: "):
            event = line[7:]
        elif line.startswith("data: "):
            data = json.loads(line[6:])
        elif line == "" and event:
            events.append((event, data))
            event, data = None, None
    return events


def placed_order(client):
    u = make_user(client)
    d = find_dish(lambda d, r: r.is_open and d.veg_type == "veg" and not d.allergens and d.price < 400)
    add(client, u, d.id)
    r = place(client, u, preview(client, u)["confirmation_id"])
    assert r.status_code == 201, r.text
    return u, r.json()


@pytest.fixture
def fast(settings_env):
    settings_env(SIM_SECONDS_PER_STAGE="1", ORDER_EVENTS_POLL_SECONDS="0.05",
                 ORDER_EVENTS_HEARTBEAT_SECONDS="0.4")


def test_streams_every_stage_then_closes(seeded_client, fast):
    u, order = placed_order(seeded_client)
    started = time.monotonic()
    with seeded_client.stream("GET", f"/orders/{order['id']}/events", headers=h(u)) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        events = parse(r.iter_lines())
    assert time.monotonic() - started < 15
    statuses = [d["status"] for e, d in events if e == "status"]
    assert statuses == STAGES
    for e, d in events:
        if e == "status":
            assert [t["stage"] for t in d["timeline"]] == STAGES[: STAGES.index(d["status"]) + 1]
            assert d["eta_minutes"] == order["eta_minutes"]
    assert any(e == "heartbeat" for e, _ in events)
    assert events[-1] == ("status", events[-1][1]) and events[-1][1]["status"] == "DELIVERED"


def test_cancel_while_streaming(seeded_client, settings_env):
    settings_env(SIM_SECONDS_PER_STAGE="30", ORDER_EVENTS_POLL_SECONDS="0.05")
    u, order = placed_order(seeded_client)
    with seeded_client.stream("GET", f"/orders/{order['id']}/events", headers=h(u)) as r:
        lines = r.iter_lines()
        first = []
        for line in lines:
            first.append(line)
            if line == "":
                break
        assert parse(first)[0][1]["status"] == "PLACED"
        assert seeded_client.post(f"/orders/{order['id']}/cancel", headers=h(u)).status_code == 200
        rest = parse(list(lines))
    assert [d["status"] for e, d in rest if e == "status"] == ["CANCELLED"]


def test_already_finished_order_sends_one_event(seeded_client, fast):
    u, order = placed_order(seeded_client)
    seeded_client.post(f"/orders/{order['id']}/cancel", headers=h(u))
    r = seeded_client.get(f"/orders/{order['id']}/events", headers=h(u))
    events = parse(r.text.splitlines())
    assert [d["status"] for _, d in events] == ["CANCELLED"]


def test_other_users_order_is_404_before_streaming(seeded_client, fast):
    _, order = placed_order(seeded_client)
    other = make_user(seeded_client)
    r = seeded_client.get(f"/orders/{order['id']}/events", headers=h(other))
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    assert not r.headers["content-type"].startswith("text/event-stream")
    assert seeded_client.get("/orders/nope/events", headers=h(other)).status_code == 404
    assert seeded_client.get(f"/orders/{order['id']}/events").status_code == 401


def test_orders_carry_restaurant_name(seeded_client):
    u, order = placed_order(seeded_client)
    assert order["restaurant_name"] and order["restaurant_name"].strip()
    listed = seeded_client.get("/orders", headers=h(u)).json()
    assert listed[0]["restaurant_name"] == order["restaurant_name"]
    assert seeded_client.get(f"/orders/{order['id']}", headers=h(u)).json()["restaurant_name"] == order["restaurant_name"]
