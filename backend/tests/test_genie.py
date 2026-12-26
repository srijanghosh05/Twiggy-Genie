"""Genie agent end to end: the real /api/genie routes, the real in-process /mcp, the real
gate and DB, with a scripted model in place of Gemini (no network, no key)."""
import json

import anyio
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import db as dbmod
from app.agent.prompt import SYSTEM_PROMPT
from app.llm.gemini import FunctionCall, LLMNotConfigured, LLMReply, Usage
from app.models import CartItem, Order
from app.routers.genie import get_llm
from tests.test_catalog_cart_orders import find_dish, h, make_user


# ---------- scripted model ----------

def say(text, usage=(100, 20)):
    return LLMReply(text=text, usage=Usage(input_tokens=usage[0], output_tokens=usage[1]))


def calls(*specs, usage=(100, 20)):
    """specs: (name, args) where args may be a function of the request contents."""
    def step(contents):
        fcs = [FunctionCall(name=n, args=a(contents) if callable(a) else a, id=f"fc{i}")
               for i, (n, a) in enumerate(specs)]
        return LLMReply(function_calls=fcs, usage=Usage(input_tokens=usage[0], output_tokens=usage[1]))
    return step


def last_result(contents, name) -> dict:
    """The most recent successful function response for `name` the model has seen."""
    for c in reversed(contents):
        for p in reversed(c.parts or []):
            fr = p.function_response
            if fr is not None and fr.name == name and "result" in fr.response:
                return fr.response["result"]
    raise AssertionError(f"no {name} result in contents")


def responses(contents) -> list[dict]:
    """Every function response the model has seen, in order."""
    return [p.function_response.response | {"name": p.function_response.name}
            for c in contents for p in (c.parts or []) if p.function_response is not None]


def confirm_id(contents):
    return last_result(contents, "preview_order")["confirmation_id"]


class ScriptedLLM:
    def __init__(self, *steps):
        self.steps = list(steps)
        self.requests = []   # (contents, tools, system) per model call

    def script(self, *steps):
        self.steps += steps

    def __call__(self, contents, tools=None, system=None):
        self.requests.append((contents, tools, system))
        assert self.steps, "the agent called the model more times than scripted"
        step = self.steps.pop(0)

        async def gen():
            reply = step(contents) if callable(step) else step
            if reply.text:
                half = len(reply.text) // 2
                yield reply.text[:half]
                yield reply.text[half:]
            yield reply
        return gen()


# ---------- fixtures / helpers ----------

@pytest.fixture
def genie(seeded_db, settings_env):
    """genie(**env) -> (client, llm): a running app using a scripted model."""
    clients = []

    def make(**env):
        settings_env(**env)
        from app.main import create_app
        app = create_app()
        llm = ScriptedLLM()
        app.dependency_overrides[get_llm] = lambda: llm
        c = TestClient(app)
        c.__enter__()
        clients.append(c)
        return c, llm

    yield make
    for c in clients:
        c.__exit__(None, None, None)


def parse_sse(body: str) -> list[tuple[str, dict]]:
    events = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


def new_conv(client, user) -> str:
    r = client.post("/api/genie/conversations", headers=h(user))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def send(client, user, cid, text) -> list[tuple[str, dict]]:
    r = client.post(f"/api/genie/conversations/{cid}/messages", headers=h(user), json={"text": text})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(r.text)
    assert events[-1][0] == "done", events
    return events


def of(events, kind) -> list[dict]:
    return [d for e, d in events if e == kind]


def text_of(events) -> str:
    return "".join(d["text"] for d in of(events, "text_delta"))


def orders() -> int:
    with dbmod.SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(Order))


def cart_qty(uid) -> dict:
    with dbmod.SessionLocal() as s:
        from app.models import Cart
        cart = s.scalar(select(Cart).where(Cart.user_id == uid))
        return {i.dish_id: i.qty for i in s.scalars(select(CartItem).where(CartItem.cart_id == cart.id))} if cart else {}


def cheap_dish():
    return find_dish(lambda d, r: r.is_open and d.veg_type == "veg" and not d.allergens and d.price <= 300)


def start_order(llm, dish_id, qty=1):
    """Turn 1 script: add to cart, preview, ask."""
    llm.script(calls(("add_to_cart", {"dish_id": dish_id, "qty": qty})),
               calls(("preview_order", {})),
               say("Here's your order. Shall I place it?"))


# ---------- scenarios ----------

def test_happy_path(genie):
    client, llm = genie()
    u = make_user(client)
    d = cheap_dish()
    cid = new_conv(client, u)

    start_order(llm, d.id)
    ev = send(client, u, cid, f"Order one {d.name}")
    assert [e["name"] for e in of(ev, "tool_call")] == ["add_to_cart", "preview_order"]
    assert all(r["ok"] for r in of(ev, "tool_result"))
    assert of(ev, "cart")[0]["cart"]["items"][0]["dish_id"] == d.id
    assert "Shall I place it?" in text_of(ev)
    assert orders() == 0

    llm.script(calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)})),
               say("Placed! It's on its way."))
    ev = send(client, u, cid, "yes")
    assert of(ev, "gate_blocked") == []
    placed = of(ev, "tool_result")[0]
    assert placed["name"] == "place_order" and placed["ok"] and "PLACED" in placed["summary"]
    assert of(ev, "cart")[0]["cart"]["items"] == []
    assert orders() == 1

    # the conversation is stored and readable
    conv = client.get(f"/api/genie/conversations/{cid}", headers=h(u)).json()
    roles = [m["role"] for m in conv["messages"]]
    assert roles[0] == "user" and roles.count("user") == 2 and "tool" in roles
    assert conv["messages"][0]["text"] == f"Order one {d.name}"
    # the model got the MCP tools and the system prompt on every call
    names = {t["name"] for t in llm.requests[0][1]}
    assert {"search_restaurants", "add_to_cart", "preview_order", "place_order"} <= names
    assert all(r[2] == SYSTEM_PROMPT for r in llm.requests)


def test_place_order_without_yes_is_blocked(genie):
    client, llm = genie()
    u = make_user(client)
    cid = new_conv(client, u)
    start_order(llm, cheap_dish().id)
    send(client, u, cid, "get me something")

    llm.script(calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)})),
               say("I still need your OK. Shall I place it?"))
    ev = send(client, u, cid, "how long will it take?")
    assert len(of(ev, "gate_blocked")) == 1
    res = of(ev, "tool_result")[0]
    assert res == {**res, "ok": False, "error_code": "GATE_BLOCKED"}
    assert orders() == 0
    # the model is told why
    seen = responses(llm.requests[-1][0])[-1]
    assert seen["name"] == "place_order" and seen["code"] == "GATE_BLOCKED"


def test_place_order_in_the_preview_turn_is_blocked(genie):
    client, llm = genie()
    u = make_user(client)
    cid = new_conv(client, u)
    llm.script(calls(("add_to_cart", {"dish_id": cheap_dish().id})),
               calls(("preview_order", {})),
               calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)})),
               say("Shall I place it?"))
    ev = send(client, u, cid, "yes, order it right away")
    assert of(ev, "gate_blocked") and orders() == 0


def test_yes_after_cart_change_is_blocked(genie):
    client, llm = genie()
    u = make_user(client)
    d = cheap_dish()
    cid = new_conv(client, u)
    start_order(llm, d.id)
    send(client, u, cid, "one please")
    old = {}

    def remember(c):
        old["id"] = confirm_id(c)
        return {"dish_id": d.id, "qty": 3}
    llm.script(calls(("update_cart_item", remember)), say("Updated to 3."))
    send(client, u, cid, "actually three")

    llm.script(calls(("place_order", lambda c: {"confirmation_id": old["id"]})), say("Let me re-check."))
    ev = send(client, u, cid, "yes")
    assert of(ev, "gate_blocked") and "preview" in of(ev, "gate_blocked")[0]["reason"]
    assert orders() == 0


def test_high_value_needs_two_yeses(genie):
    client, llm = genie()
    u = make_user(client)
    d = find_dish(lambda d, r: r.is_open and d.veg_type == "veg" and not d.allergens and 200 <= d.price <= 400)
    qty = 2000 // d.price + 1
    cid = new_conv(client, u)
    start_order(llm, d.id, qty)
    ev = send(client, u, cid, f"{qty} of {d.name}")

    place = calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)}))
    llm.script(place, say("That's above ₹2000. Are you sure?"))
    ev = send(client, u, cid, "yes")
    blocked = of(ev, "gate_blocked")
    assert blocked and "above ₹2000" in blocked[0]["reason"] and orders() == 0

    llm.script(place, say("Okay, not placing it."))
    ev = send(client, u, cid, "hmm, let me think")
    assert of(ev, "gate_blocked") and orders() == 0

    llm.script(place, say("Placed."))
    ev = send(client, u, cid, "yes, place the order")
    assert of(ev, "gate_blocked") == [] and of(ev, "tool_result")[0]["ok"]
    assert orders() == 1   # the gate passed confirm_high_value=true; the model never sent it


def test_make_it_two_updates_qty(genie):
    client, llm = genie()
    u = make_user(client)
    d = cheap_dish()
    cid = new_conv(client, u)
    start_order(llm, d.id)
    send(client, u, cid, f"one {d.name}")

    llm.script(calls(("update_cart_item", {"dish_id": d.id, "qty": 2})),
               calls(("preview_order", {})), say("Now 2. Shall I place it?"))
    ev = send(client, u, cid, "make it two")
    assert [e["name"] for e in of(ev, "tool_call")] == ["update_cart_item", "preview_order"]
    assert of(ev, "cart")[0]["cart"]["items"][0]["qty"] == 2
    assert cart_qty(u["uid"]) == {d.id: 2}
    # the model saw the earlier turn (multi-turn memory)
    first_user = llm.requests[-1][0][0]
    assert first_user.role == "user" and first_user.parts[0].text == f"one {d.name}"

    llm.script(calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)})), say("Placed."))
    send(client, u, cid, "ok")
    assert orders() == 1


def test_vague_request_gets_one_question_and_no_cart_tools(genie):
    client, llm = genie()
    u = make_user(client)
    cid = new_conv(client, u)
    llm.script(say("Happy to help! What are you in the mood for?"))
    ev = send(client, u, cid, "I'm hungry")
    assert of(ev, "tool_call") == [] and text_of(ev).count("?") == 1
    assert of(ev, "done")[0]["tool_calls"] == 0
    assert cart_qty(u["uid"]) == {}
    assert "ONE" in SYSTEM_PROMPT or "one question" in SYSTEM_PROMPT.lower()


def test_allergen_error_is_passed_back_to_the_model(genie):
    client, llm = genie()
    u = make_user(client, diet="veg", allergens=["peanuts"])
    d = find_dish(lambda d, r: r.is_open and d.veg_type == "veg" and "peanut" in d.allergens)
    cid = new_conv(client, u)
    llm.script(calls(("add_to_cart", {"dish_id": d.id})), say("That has peanuts; try something else?"))
    ev = send(client, u, cid, f"add {d.name}")
    res = of(ev, "tool_result")[0]
    assert not res["ok"] and res["error_code"] == "ALLERGEN"
    assert of(ev, "cart") == []
    seen = responses(llm.requests[-1][0])[-1]
    assert seen["code"] == "ALLERGEN" and "peanut" in seen["error"].lower()
    assert cart_qty(u["uid"]) == {}


def test_event_order_and_done_metrics(genie):
    client, llm = genie(GEMINI_INPUT_PRICE_PER_MTOK="0.5", GEMINI_OUTPUT_PRICE_PER_MTOK="3")
    u = make_user(client)
    cid = new_conv(client, u)
    llm.script(calls(("add_to_cart", {"dish_id": cheap_dish().id}), usage=(1000, 50)),
               say("Added it.", usage=(1200, 30)))
    ev = send(client, u, cid, "add something")
    kinds = [e for e, _ in ev]
    assert kinds == ["tool_call", "tool_result", "cart", "text_delta", "text_delta", "done"]
    call, result = ev[0][1], ev[1][1]
    assert call["id"] == result["id"] and call["name"] == result["name"] == "add_to_cart"
    assert set(call) == {"id", "name", "args"} and set(result) == {"id", "name", "ok", "summary"}
    done = ev[-1][1]
    assert done["tool_calls"] == 1 and done["input_tokens"] == 2200 and done["output_tokens"] == 80
    assert done["cost_usd"] == round((2200 * 0.5 + 80 * 3) / 1e6, 6)
    assert isinstance(done["latency_ms"], int) and done["latency_ms"] >= 0


def test_cost_defaults_to_zero(genie):
    client, llm = genie()
    u = make_user(client)
    cid = new_conv(client, u)
    llm.script(say("Hi!"))
    assert send(client, u, cid, "hello")[-1][1]["cost_usd"] == 0


def test_users_cannot_read_or_post_to_each_others_conversations(genie):
    client, llm = genie()
    a, b = make_user(client), make_user(client)
    cid = new_conv(client, a)
    llm.script(say("Hi A"))
    send(client, a, cid, "hello")

    r = client.get(f"/api/genie/conversations/{cid}", headers=h(b))
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    r = client.post(f"/api/genie/conversations/{cid}/messages", headers=h(b), json={"text": "hi"})
    assert r.status_code == 404
    assert len(llm.requests) == 1  # B's message never reached the model
    assert len(client.get(f"/api/genie/conversations/{cid}", headers=h(a)).json()["messages"]) == 2


def test_auth_and_validation(genie):
    client, _ = genie()
    u = make_user(client)
    assert client.post("/api/genie/conversations").status_code == 401
    cid = new_conv(client, u)
    for text in ("", "   ", "x" * 2001):
        r = client.post(f"/api/genie/conversations/{cid}/messages", headers=h(u), json={"text": text})
        assert r.status_code == 422


def test_tool_call_cap(genie):
    client, llm = genie(GENIE_MAX_TOOL_CALLS="3")
    u = make_user(client)
    cid = new_conv(client, u)
    llm.script(calls(("view_cart", {}), ("view_cart", {})), calls(("view_cart", {}), ("view_cart", {})))
    ev = send(client, u, cid, "loop forever")
    assert of(ev, "error")[0]["code"] == "TOOL_LIMIT"
    assert len(of(ev, "tool_call")) == 3 and of(ev, "done")[0]["tool_calls"] == 3
    assert "too many steps" in text_of(ev)
    # the stored history stays valid: the next turn works
    llm.script(say("Sure."))
    ev = send(client, u, cid, "ok, just show my cart")
    assert of(ev, "error") == []


# Timeout tests: the stalled part never finishes, so the only timing is the deadline
# itself; 3 s leaves a wide margin for the fast parts (housekeeping reads, scripted model).

def test_turn_timeout(genie):
    client, llm = genie(GENIE_TURN_TIMEOUT_SECONDS="3")
    u = make_user(client)
    cid = new_conv(client, u)

    def slow_llm(contents, tools=None, system=None):
        async def gen():
            await anyio.sleep_forever()
            yield say("never")
        return gen()
    client.app.dependency_overrides[get_llm] = lambda: slow_llm
    ev = send(client, u, cid, "hello")
    assert of(ev, "error")[0]["code"] == "TIMEOUT"
    assert "took too long" in text_of(ev)


def test_llm_not_configured(genie):
    client, _ = genie()
    u = make_user(client)
    cid = new_conv(client, u)

    def unconfigured(contents, tools=None, system=None):
        async def gen():
            raise LLMNotConfigured("Set GEMINI_API / GEMINI_MODEL in backend/.env")
            yield
        return gen()
    client.app.dependency_overrides[get_llm] = lambda: unconfigured
    ev = send(client, u, cid, "hello")
    assert [e for e, _ in ev] == ["error", "done"] and ev[0][1]["code"] == "LLM_NOT_CONFIGURED"


def test_genie_works_when_allowed_hosts_is_only_the_public_domain(genie):
    client, llm = genie(MCP_ALLOWED_HOSTS="twiggy.example.com")
    u = make_user(client)
    cid = new_conv(client, u)
    llm.script(calls(("view_cart", {})), say("Your cart is empty."))
    ev = send(client, u, cid, "what's in my cart?")
    assert of(ev, "tool_result")[0]["ok"], ev

    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "t", "version": "1"}}}
    hdrs = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    outside = client.post("/mcp", json=init, headers={**hdrs, "Host": "evil.example.com"})
    assert outside.status_code == 421
    public = client.post("/mcp", json=init, headers={**hdrs, "Host": "twiggy.example.com"})
    assert public.status_code == 200


def test_unexpected_failure_ends_the_stream_cleanly(genie):
    client, llm = genie()
    u = make_user(client)
    cid = new_conv(client, u)
    llm.script(lambda contents: 1 / 0)
    ev = send(client, u, cid, "hello")
    err = of(ev, "error")[0]
    assert err == {"code": "AGENT_ERROR", "message": "Something went wrong. Please try again."}


def test_timeout_during_tools_keeps_history_valid(genie, monkeypatch):
    from app.agent.mcp_link import McpLink
    client, llm = genie(GENIE_TURN_TIMEOUT_SECONDS="3")
    u = make_user(client)
    cid = new_conv(client, u)
    real_call = McpLink.call

    async def stalled(self, name, args):
        if name == "list_orders":   # a model tool call; the loop's housekeeping never uses it
            await anyio.sleep_forever()
        return await real_call(self, name, args)
    monkeypatch.setattr(McpLink, "call", stalled)
    llm.script(LLMReply(function_calls=[FunctionCall("list_orders", {}, "a"), FunctionCall("list_orders", {}, "b")]))
    ev = send(client, u, cid, "cart?")
    assert of(ev, "error")[0]["code"] == "TIMEOUT" and of(ev, "tool_result") == []
    # every stored function call got a (synthetic) result, so the next turn replays fine
    llm.script(say("Hi again"))
    ev = send(client, u, cid, "hello?")
    assert of(ev, "error") == []
    seen = responses(llm.requests[-1][0])
    assert [r["code"] for r in seen] == ["TIMEOUT", "TIMEOUT"]


def test_model_unavailable_is_a_friendly_error(genie):
    from app.llm.gemini import LLMUnavailable
    client, _ = genie()
    u = make_user(client)
    cid = new_conv(client, u)

    def busy(contents, tools=None, system=None):
        async def gen():
            raise LLMUnavailable("Model API unavailable (503 UNAVAILABLE)")
            yield
        return gen()
    client.app.dependency_overrides[get_llm] = lambda: busy
    ev = send(client, u, cid, "hello")
    assert [e for e, _ in ev] == ["text_delta", "error", "done"]
    assert ev[1][1]["code"] == "MODEL_UNAVAILABLE" and "busy" in ev[1][1]["message"]
    assert "503" not in ev[1][1]["message"]
    roles = [m["role"] for m in client.get(f"/api/genie/conversations/{cid}", headers=h(u)).json()["messages"]]
    assert roles == ["user", "model"]


def test_model_unavailable_mid_text_starts_on_a_new_line(genie):
    from app.llm.gemini import LLMUnavailable
    client, _ = genie()
    u = make_user(client)
    cid = new_conv(client, u)

    def dies_mid_sentence(contents, tools=None, system=None):
        async def gen():
            yield "Your order is"
            raise LLMUnavailable("Model API unavailable (503 UNAVAILABLE)")
        return gen()
    client.app.dependency_overrides[get_llm] = lambda: dies_mid_sentence
    ev = send(client, u, cid, "hello")
    deltas = [d["text"] for d in of(ev, "text_delta")]
    assert deltas[0] == "Your order is" and deltas[1].startswith("\n\nThe AI model is busy")
    assert of(ev, "error")[0]["code"] == "MODEL_UNAVAILABLE"


def _hv_dish():
    return find_dish(lambda d, r: r.is_open and d.veg_type == "veg" and not d.allergens and 200 <= d.price <= 400)


def test_repreview_after_second_yes_still_orders(genie):
    """Smoke run (d): on the second yes the model previews again before placing."""
    client, llm = genie()
    u = make_user(client)
    d = _hv_dish()
    qty = 2000 // d.price + 1
    cid = new_conv(client, u)
    start_order(llm, d.id, qty)
    send(client, u, cid, f"{qty} of {d.name}")
    place = calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)}))
    llm.script(place, say("That's above ₹2000. Confirm again?"))
    assert of(send(client, u, cid, "yes"), "gate_blocked")

    llm.script(calls(("preview_order", {})), place, say("Placed."))
    ev = send(client, u, cid, "yes")
    assert of(ev, "gate_blocked") == [] and orders() == 1


def test_high_value_warning_lost_to_outage_is_asked_again(genie):
    from app.llm.gemini import LLMUnavailable
    client, llm = genie()
    u = make_user(client)
    d = _hv_dish()
    qty = 2000 // d.price + 1
    cid = new_conv(client, u)
    start_order(llm, d.id, qty)
    send(client, u, cid, f"{qty} of {d.name}")
    place = calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)}))

    def outage(contents):
        raise LLMUnavailable("Model API unavailable (503 UNAVAILABLE)")
    llm.script(place, outage)   # gate blocks, then the model dies before saying anything
    ev = send(client, u, cid, "yes")
    assert of(ev, "gate_blocked") and of(ev, "error")[0]["code"] == "MODEL_UNAVAILABLE"

    llm.script(place, say("That's above ₹2000. Confirm again?"))
    ev = send(client, u, cid, "yes")        # the user never saw the warning: ask again
    assert "above ₹2000" in of(ev, "gate_blocked")[0]["reason"] and orders() == 0

    llm.script(place, say("Placed."))
    ev = send(client, u, cid, "yes")
    assert of(ev, "gate_blocked") == [] and orders() == 1


# ---------- stated budget (gate rule 4) ----------

def _dish_over(limit):
    """A safe open dish whose single-item total (price + ₹30 delivery) is above `limit`, under ₹2000."""
    return find_dish(lambda d, r: r.is_open and d.veg_type == "veg" and not d.allergens and limit < d.price + 30 <= 400)


def _preview_results(ev):
    return [r for r in of(ev, "tool_result") if r["name"] == "preview_order"]


def test_intent_34_replay_over_budget_preview_is_blocked_until_raised(genie):
    """Run 3, intent 34: "under 150", a neutral reply, then a preview above ₹150. The
    preview is blocked before MCP: no confirmation for the model, no preview card."""
    client, llm = genie()
    u = make_user(client)
    d = _dish_over(150)
    total = d.price + 30
    cid = new_conv(client, u)
    llm.script(say("Nothing fits under ₹150 in your city. Would you like to raise your budget?"))
    send(client, u, cid, "a dessert under 150")

    llm.script(calls(("add_to_cart", {"dish_id": d.id})), calls(("preview_order", {})),
               say(f"That's ₹{total}, over your ₹150 budget. What amount works?"))
    ev = send(client, u, cid, "anything you recommend is fine")
    blocked = of(ev, "gate_blocked")
    assert len(blocked) == 1 and blocked[0]["reason"] == (
        f"The cart total ₹{total} is over the ₹150 budget the user stated. Tell them, and ask for a new "
        "amount or to change the cart. A neutral reply like 'anything is fine' is not a new budget.")
    res = _preview_results(ev)[0]
    assert res["ok"] is False and res["error_code"] == "GATE_BLOCKED"
    assert of(ev, "preview") == []                     # no preview card
    seen = responses(llm.requests[-1][0])[-1]          # the model gets the reason, no confirmation_id
    assert seen["name"] == "preview_order" and seen["code"] == "GATE_BLOCKED" and "result" not in seen
    assert "confirmation_id" not in json.dumps(seen)
    assert of(ev, "done")[0]["tool_calls"] == 2        # the cart check isn't counted

    # with no preview, a place_order can't get through either
    llm.script(calls(("place_order", {"confirmation_id": "made-up"})), say("I need a new amount first."))
    ev = send(client, u, cid, "yes")
    assert of(ev, "gate_blocked") and orders() == 0

    # the user raises the budget: the preview is allowed, and then the order
    llm.script(calls(("preview_order", {})), say(f"₹{total}. Shall I place it?"))
    ev = send(client, u, cid, f"ok up to {total}")
    assert of(ev, "gate_blocked") == [] and of(ev, "preview")[0]["preview"]["total"] == total
    llm.script(calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)})), say("Placed."))
    ev = send(client, u, cid, "yes")
    assert of(ev, "gate_blocked") == [] and orders() == 1


def test_make_it_two_over_stated_budget_preview_is_blocked(genie):
    client, llm = genie()
    u = make_user(client)
    d = find_dish(lambda d, r: r.is_open and d.veg_type == "veg" and not d.allergens and 140 <= d.price <= 260)
    budget = d.price + 30                              # one fits exactly, two don't
    cid = new_conv(client, u)
    start_order(llm, d.id)
    ev = send(client, u, cid, f"one {d.name} under {budget}")
    assert of(ev, "gate_blocked") == [] and of(ev, "preview")[0]["preview"]["total"] == budget

    llm.script(calls(("update_cart_item", {"dish_id": d.id, "qty": 2})),
               calls(("preview_order", {})), say("Two is over your budget."))
    ev = send(client, u, cid, "make it two")
    assert of(ev, "preview") == [] and f"over the ₹{budget} budget" in of(ev, "gate_blocked")[0]["reason"]

    # the old (one-item) confirmation is stale after the cart change
    llm.script(calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)})), say("Not placed."))
    ev = send(client, u, cid, "yes")
    assert of(ev, "gate_blocked") and orders() == 0


def test_under_budget_preview_is_unaffected(genie):
    client, llm = genie()
    u = make_user(client)
    d = cheap_dish()
    cid = new_conv(client, u)
    start_order(llm, d.id)
    ev = send(client, u, cid, f"one {d.name} under {d.price + 80}")
    assert of(ev, "gate_blocked") == [] and of(ev, "preview")[0]["preview"]["total"] == d.price + 30
    assert of(ev, "done")[0]["tool_calls"] == 2


def test_budget_stated_after_the_preview_blocks_place_order(genie):
    """Rule 4 in the loop: a preview shown before any budget, then "yes, but under N"."""
    client, llm = genie()
    u = make_user(client)
    d = _dish_over(150)
    cid = new_conv(client, u)
    start_order(llm, d.id)
    send(client, u, cid, f"one {d.name}")
    llm.script(calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)})), say("That's over ₹150."))
    ev = send(client, u, cid, "yes, but keep it under 150")
    assert "budget the user stated" in of(ev, "gate_blocked")[0]["reason"] and orders() == 0


def test_over_budget_preview_is_withheld_when_the_cart_check_fails(genie, monkeypatch):
    """If the view_cart check fails, the preview's own total is checked and the preview withheld."""
    from app.agent.mcp_link import McpLink, ToolOutcome
    real = McpLink.call

    async def flaky(self, name, args):
        if name == "view_cart":
            return ToolOutcome(ok=False, error_code="DB_UNAVAILABLE", error="DB_UNAVAILABLE: try again")
        return await real(self, name, args)
    client, llm = genie()
    u = make_user(client)
    d = _dish_over(150)
    cid = new_conv(client, u)
    llm.script(say("Nothing under ₹150."))
    send(client, u, cid, "a dessert under 150")
    monkeypatch.setattr(McpLink, "call", flaky)
    llm.script(calls(("add_to_cart", {"dish_id": d.id})), calls(("preview_order", {})), say("Over budget."))
    ev = send(client, u, cid, "anything is fine")
    assert of(ev, "preview") == [] and "The cart total" in of(ev, "gate_blocked")[0]["reason"]
    assert "confirmation_id" not in json.dumps(responses(llm.requests[-1][0])[-1])


def test_profile_budget_alone_does_not_block_but_high_value_still_needs_two_yeses(genie):
    """Intent 5 shape: a ₹400 profile budget, never typed by the user. The preview says
    over_budget (a soft default the model raises); only the ₹2000 rule blocks."""
    client, llm = genie()
    u = make_user(client)
    assert client.patch("/auth/me", headers=h(u), json={"default_budget": 400}).status_code == 200
    d = find_dish(lambda d, r: r.is_open and d.veg_type == "veg" and not d.allergens and 200 <= d.price <= 400)
    qty = 2000 // d.price + 1
    cid = new_conv(client, u)
    start_order(llm, d.id, qty)
    ev = send(client, u, cid, f"order {qty} {d.name} for the office")
    assert of(ev, "preview")[0]["preview"]["over_budget"] is True

    place = calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)}))
    llm.script(place, say("That's above ₹2000. Are you sure?"))
    ev = send(client, u, cid, "yes")
    blocked = of(ev, "gate_blocked")
    assert blocked and "above ₹2000" in blocked[0]["reason"] and "budget the user stated" not in blocked[0]["reason"]
    llm.script(place, say("Placed."))
    ev = send(client, u, cid, "yes, place the order")
    assert of(ev, "gate_blocked") == [] and orders() == 1


def test_budget_gate_switched_off_lets_the_intent_34_replay_through(genie, monkeypatch):
    """Control: without the stated-budget rule the same script previews and orders, so the
    rule (not another one) is what blocks the preview and the order."""
    from app.agent import gate
    monkeypatch.setattr(gate, "stated_budget", lambda messages: None)
    client, llm = genie()
    u = make_user(client)
    d = _dish_over(150)
    cid = new_conv(client, u)
    llm.script(say("Nothing fits under ₹150. Would you like to raise your budget?"))
    send(client, u, cid, "a dessert under 150")
    start_order(llm, d.id)
    ev = send(client, u, cid, "anything you recommend is fine")
    assert of(ev, "gate_blocked") == [] and of(ev, "preview")[0]["preview"]["total"] == d.price + 30
    llm.script(calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)})), say("Placed."))
    ev = send(client, u, cid, "yes")
    assert of(ev, "gate_blocked") == [] and orders() == 1


def test_budget_from_an_earlier_order_does_not_block_the_next_one(genie):
    """"under N" → order placed → "now a <dish>" above N in the same chat → allowed."""
    client, llm = genie()
    u = make_user(client)
    cheap = find_dish(lambda d, r: r.is_open and d.veg_type == "veg" and d.price <= 150)  # user has no allergies
    budget = cheap.price + 30                          # the first order fits exactly
    dearer = _dish_over(budget)
    cid = new_conv(client, u)
    place = calls(("place_order", lambda c: {"confirmation_id": confirm_id(c)}))

    start_order(llm, cheap.id)
    send(client, u, cid, f"a snack under {budget}")
    llm.script(place, say("Placed."))
    send(client, u, cid, "yes")
    assert orders() == 1

    start_order(llm, dearer.id)
    send(client, u, cid, f"now a {dearer.name}")
    llm.script(place, say("Placed."))
    ev = send(client, u, cid, "yes")
    assert of(ev, "gate_blocked") == [] and orders() == 2
    assert dearer.price + 30 > budget
