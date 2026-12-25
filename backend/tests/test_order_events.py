"""GET /orders/{id}/events: live order tracking over SSE.

No test here depends on real time: the stream logic (tracking_stream) is driven with a
fake clock, and the HTTP tests either script the status sequence or use orders whose
status can't change during the test (very long stages, or already finished)."""
import json

import anyio
import pytest

from app.routers import orders as orders_router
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


def tracking(status):
    return {"status": status, "timeline": [], "eta_minutes": 30}


# ---------- the stream logic, with a fake clock ----------

class FakeTime:
    def __init__(self):
        self.now = 0.0

    def clock(self):
        return self.now

    async def sleep(self, seconds):
        self.now += seconds


def drive(statuses, *, poll=2, heartbeat=15, disconnect_after=None):
    """Run tracking_stream over a scripted status per poll; return (events, polls)."""
    t, polls = FakeTime(), []

    async def fetch():
        polls.append(t.now)
        return tracking(statuses[len(polls)])

    async def disconnected():
        return disconnect_after is not None and t.now >= disconnect_after

    async def run():
        return [(e, d["status"] if e == "status" else None) async for e, d in orders_router.tracking_stream(
            tracking(statuses[0]), fetch, poll_seconds=poll, heartbeat_seconds=heartbeat,
            sleep=t.sleep, clock=t.clock, disconnected=disconnected)]

    return anyio.run(run), polls


def test_status_on_change_heartbeat_when_idle_and_nothing_after_the_end():
    # one status per 2 s poll: PLACED for 20 s, then each later stage once
    statuses = ["PLACED"] * 11 + ["ACCEPTED", "PREPARING", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    events, polls = drive(statuses, poll=2, heartbeat=15)
    assert events == [
        ("status", "PLACED"),
        ("heartbeat", None),          # 16 s without an event
        ("status", "ACCEPTED"), ("status", "PREPARING"),
        ("status", "OUT_FOR_DELIVERY"), ("status", "DELIVERED"),
    ]
    assert polls == [2.0 * i for i in range(1, 16)]   # every poll_seconds, stops at DELIVERED


def test_heartbeat_timer_restarts_after_each_event():
    # a status change at 14 s means no heartbeat until 15 s after it
    statuses = ["PLACED"] * 7 + ["ACCEPTED"] * 9 + ["CANCELLED"]   # ACCEPTED at 14 s, heartbeat at 30 s
    events, _ = drive(statuses, poll=2, heartbeat=15)
    assert events == [("status", "PLACED"), ("status", "ACCEPTED"), ("heartbeat", None), ("status", "CANCELLED")]


@pytest.mark.parametrize("final", ["DELIVERED", "CANCELLED"])
def test_finished_order_sends_one_event_and_never_polls(final):
    events, polls = drive([final])
    assert events == [("status", final)] and polls == []


def test_stops_when_the_client_disconnects():
    events, polls = drive(["PLACED"] * 100, poll=2, disconnect_after=7)
    assert events == [("status", "PLACED")] and polls == [2.0, 4.0, 6.0]


# ---------- over HTTP ----------

def placed_order(client):
    u = make_user(client)
    d = find_dish(lambda d, r: r.is_open and d.veg_type == "veg" and not d.allergens and d.price < 400)
    add(client, u, d.id)
    r = place(client, u, preview(client, u)["confirmation_id"])
    assert r.status_code == 201, r.text
    return u, r.json()


def test_http_streams_every_stage_then_closes(seeded_client, settings_env, monkeypatch):
    settings_env(ORDER_EVENTS_POLL_SECONDS="0")
    u, order = placed_order(seeded_client)
    script = iter(["PLACED", "ACCEPTED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"])
    monkeypatch.setattr(orders_router, "_tracking", lambda user_id, order_id: tracking(next(script)))
    with seeded_client.stream("GET", f"/orders/{order['id']}/events", headers=h(u)) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        events = parse(r.iter_lines())
    assert [d["status"] for e, d in events if e == "status"] == STAGES
    assert events[-1][0] == "status" and events[-1][1]["status"] == "DELIVERED"
    # the first event is real data from the DB
    assert events[0][1]["eta_minutes"] == order["eta_minutes"]
    assert [t["stage"] for t in events[0][1]["timeline"]] == ["PLACED"]


def test_cancel_while_streaming(seeded_client, settings_env):
    # stages last an hour, so only the cancel can change the status during the test
    settings_env(SIM_SECONDS_PER_STAGE="3600", ORDER_EVENTS_POLL_SECONDS="0.05")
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
    assert rest[-1][1]["timeline"][-1]["stage"] == "CANCELLED"


def test_already_finished_order_sends_one_event(seeded_client):
    u, order = placed_order(seeded_client)
    seeded_client.post(f"/orders/{order['id']}/cancel", headers=h(u))
    r = seeded_client.get(f"/orders/{order['id']}/events", headers=h(u))
    assert [d["status"] for _, d in parse(r.text.splitlines())] == ["CANCELLED"]


def test_other_users_order_is_404_before_streaming(seeded_client):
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
