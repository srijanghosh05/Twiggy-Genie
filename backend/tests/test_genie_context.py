"""Stage 1 Genie additions: preview / order_placed events, the loop's housekeeping
snapshot (never counted as tool use), notes about outside changes, and Stop."""
import pytest

from app.agent.loop import CONTEXT_ROLE, run_turn
from app.domain import conversations
from app import db as dbmod
from app.models import User
from tests.test_catalog_cart_orders import h, make_user
from tests.test_genie import (calls, cheap_dish, confirm_id, genie, new_conv, of, responses, say,  # noqa: F401
                              send, start_order)


def last_user_parts(llm):
    contents = llm.requests[-1][0]
    user_contents = [c for c in contents if c.role == "user" and c.parts[0].text is not None]
    return [p.text for p in user_contents[-1].parts]


def stored(uid, cid):
    with dbmod.SessionLocal() as db:
        return conversations.history(db, db.get(User, uid), cid)


def test_preview_and_order_placed_events(genie):
    client, llm = genie()
    u = make_user(client)
    cid = new_conv(client, u)
    start_order(llm, cheap_dish().id)
    ev = send(client, u, cid, "order something")
    prev = of(ev, "preview")
    assert len(prev) == 1
    p = prev[0]["preview"]
    assert p["confirmation_id"] and p["items"] and {"total", "eta_minutes", "over_budget", "high_value"} <= set(p)
    kinds = [e for e, _ in ev]
    assert kinds.index("preview") == kinds.index("tool_result", kinds.index("tool_result") + 1) + 1

    llm.script(calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)})), say("Placed!"))
    ev = send(client, u, cid, "yes")
    placed = of(ev, "order_placed")
    assert len(placed) == 1
    orders = client.get("/orders", headers=h(u)).json()
    assert placed[0]["order_id"] == orders[0]["id"]


def test_housekeeping_calls_are_not_tool_calls(genie):
    client, llm = genie(GENIE_MAX_TOOL_CALLS="1")
    u = make_user(client)
    cid = new_conv(client, u)
    llm.script(calls(("add_to_cart", {"dish_id": cheap_dish().id})), say("Added."))
    ev = send(client, u, cid, "add one")
    # view_cart + get_profile ran at the start and view_cart at the end, but only the
    # model's add_to_cart counts, is shown, and uses the 1-call budget
    assert [d["name"] for d in of(ev, "tool_call")] == ["add_to_cart"]
    assert of(ev, "done")[0]["tool_calls"] == 1 and of(ev, "error") == []


def test_outside_changes_are_noted_once_and_hidden(genie):
    client, llm = genie()
    u = make_user(client)
    d = cheap_dish()
    cid = new_conv(client, u)
    llm.script(calls(("add_to_cart", {"dish_id": d.id})), say("Added one."))
    send(client, u, cid, "add one")
    assert last_user_parts(llm) == ["add one"]               # first turn: nothing to note

    llm.script(say("Anything else?"))
    send(client, u, cid, "thanks")
    assert last_user_parts(llm) == ["thanks"]                # the agent's own change isn't "outside"

    # the user edits the cart and profile in the app
    assert client.patch(f"/cart/items/{d.id}", headers=h(u), json={"qty": 3}).status_code == 200
    assert client.patch("/auth/me", headers=h(u), json={"default_budget": 900}).status_code == 200
    llm.script(say("I see 3 now."))
    send(client, u, cid, "what's in my cart?")
    parts = last_user_parts(llm)
    assert parts[0] == "what's in my cart?" and len(parts) == 2
    note = parts[1]
    assert "not typed by the user" in note and "cart and profile" in note
    assert '"qty": 3' in note and '"budget": 900' in note

    llm.script(say("Still 3."))
    send(client, u, cid, "ok")
    assert last_user_parts(llm) == ["ok"]                    # noted once, not every turn
    # the earlier note stays in the replayed history, attached to its turn
    replay = [p.text for c in llm.requests[-1][0] for p in c.parts if p.text]
    assert sum("not typed by the user" in t for t in replay) == 1

    # never in the visible transcript
    conv = client.get(f"/api/genie/conversations/{cid}", headers=h(u)).json()
    assert all(m["role"] != CONTEXT_ROLE for m in conv["messages"])
    assert all("not typed by the user" not in (m["text"] or "") for m in conv["messages"])
    assert any(m["role"] == CONTEXT_ROLE for m in stored(u["uid"], cid))


def test_profile_only_change_is_noted(genie):
    client, llm = genie()
    u = make_user(client)
    cid = new_conv(client, u)
    llm.script(say("Hi!"))
    send(client, u, cid, "hi")
    client.patch("/auth/me", headers=h(u), json={"allergens": ["peanut"]})
    llm.script(say("Noted."))
    send(client, u, cid, "hello again")
    note = last_user_parts(llm)[1]
    assert "the profile changed" in note and "peanut" in note and '"cart"' not in note


def test_stop_mid_turn_keeps_history_valid(genie):
    client, llm = genie()
    u = make_user(client)
    cid = new_conv(client, u)
    token = u["Authorization"].split(" ", 1)[1]
    llm.script(calls(("view_cart", {}), ("list_orders", {})))

    async def stop_after_first_tool_call():
        turn = run_turn(app=client.app, user_id=u["uid"], token=token, conversation_id=cid,
                        text="show me stuff", llm=llm)
        first = await turn.__anext__()
        assert first[0] == "tool_call"
        await turn.aclose()          # what the router does when the client goes away

    client.portal.call(stop_after_first_tool_call)
    history = stored(u["uid"], cid)
    tool = [m for m in history if m["role"] == "tool"][-1]["content"]["results"]
    assert [r["error_code"] for r in tool] == ["STOPPED", "STOPPED"]
    assert history[-1]["role"] == "model" and history[-1]["content"]["notice"] == "STOPPED"

    llm.script(say("Hi again"))
    ev = send(client, u, cid, "hello")
    assert of(ev, "error") == []
    assert [r["code"] for r in responses(llm.requests[-1][0])] == ["STOPPED", "STOPPED"]


def test_list_conversations(genie):
    client, llm = genie()
    a, b = make_user(client), make_user(client)
    first = new_conv(client, a)
    empty = new_conv(client, a)
    llm.script(say("Sure."))
    send(client, a, first, "   I want   something spicy for dinner tonight, maybe a biryani or a curry?  ")
    other = new_conv(client, b)

    listed = client.get("/api/genie/conversations", headers=h(a)).json()
    assert [c["id"] for c in listed] == [first, empty]          # most recently active first
    assert listed[0]["title"].startswith("I want something spicy for dinner") and len(listed[0]["title"]) <= 60
    assert listed[0]["title"].endswith("…")
    assert listed[1]["title"] == "New chat"
    assert {"id", "title", "created_at", "updated_at"} == set(listed[0])
    assert listed[0]["updated_at"] >= listed[0]["created_at"]
    # UTC with an explicit offset (SQLite returns naive datetimes; browsers would read those as local time)
    assert all(c["created_at"].endswith("+00:00") and c["updated_at"].endswith("+00:00") for c in listed)
    conv = client.get(f"/api/genie/conversations/{first}", headers=h(a)).json()
    assert conv["created_at"].endswith("+00:00") and all(m["created_at"].endswith("+00:00") for m in conv["messages"])
    assert other not in [c["id"] for c in listed]               # per-user
    assert client.get("/api/genie/conversations").status_code == 401
