"""The Genie dev scripts' client code, offline: SSE parsing, formatting, and the HTTP
client driven through the in-process app with a scripted model."""
import pytest

from scripts import genie_chat
from scripts.genie_client import (PLAIN, GenieClient, GenieError, fmt_cart, fmt_done, mask, parse_sse,
                                  render)
from tests.test_genie import calls, genie, say  # noqa: F401  (genie is a fixture)


def test_parse_sse_events_comments_and_multiline():
    lines = [": keepalive", "event: text_delta", 'data: {"text": "Hi ₹"}', "",
             "event: done", 'data: {"tool_calls": 0,', 'data:  "latency_ms": 5}', "", ""]
    assert list(parse_sse(lines)) == [("text_delta", {"text": "Hi ₹"}),
                                      ("done", {"tool_calls": 0, "latency_ms": 5})]


def test_parse_sse_last_event_without_blank_line():
    assert list(parse_sse(["event: error", 'data: {"code": "X"}'])) == [("error", {"code": "X"})]


def test_render_lines():
    assert render("text_delta", {"text": "x"}) is None
    assert render("tool_call", {"name": "get_menu", "args": {"restaurant_id": "R001"}}) == \
        '→ get_menu(restaurant_id="R001")'
    assert render("tool_result", {"name": "view_cart", "ok": True, "summary": "cart: 1 items, ₹200"}) == \
        "✓ view_cart: cart: 1 items, ₹200"
    assert render("tool_result", {"name": "add_to_cart", "ok": False, "error_code": "ALLERGEN",
                                  "summary": "ALLERGEN: contains peanut"}).startswith("✗ add_to_cart: ALLERGEN")
    assert render("gate_blocked", {"reason": "no yes"}) == "GATE BLOCKED: no yes"
    preview = {"restaurant": {"name": "Dosa Den"}, "items": [{"name": "Dosa", "qty": 2}], "total": 2270,
               "eta_minutes": 31, "high_value": True, "over_budget": True, "budget": 500}
    assert render("preview", {"preview": preview}) == \
        "PREVIEW: Dosa × 2 · ₹2270 · ETA 31 min (Dosa Den) · HIGH VALUE · over budget ₹500"
    assert render("error", {"code": "TIMEOUT", "message": "slow"}) == "ERROR TIMEOUT: slow"
    assert "\033[" in render("gate_blocked", {"reason": "r"}, genie_chat.Style(True))
    assert "\033[" not in render("gate_blocked", {"reason": "r"}, PLAIN)


def test_fmt_done_cart_and_mask():
    assert fmt_done({"tool_calls": 3, "latency_ms": 4210, "input_tokens": 1234, "output_tokens": 210,
                     "cost_usd": 0.0004}) == "[3 tools · 4.2s · 1,234 in / 210 out tokens · $0.0004]"
    cart = {"restaurant": {"name": "Dosa Darbar"}, "total": 530,
            "items": [{"name": "Masala Dosa", "qty": 2}, {"name": "Filter Coffee", "qty": 1}]}
    assert fmt_cart(cart) == "cart: Masala Dosa × 2, Filter Coffee × 1 · ₹530 (Dosa Darbar)"
    assert fmt_cart({"items": []}) == "cart: empty"
    assert mask("abcdefghijklmnop") == "abcdefgh…" and "ijkl" not in mask("abcdefghijklmnop")


def test_unreachable_server_is_a_readable_error():
    c = GenieClient("http://127.0.0.1:9")
    with pytest.raises(GenieError, match="Can't reach"):
        c.get_eval_token(diet="veg", allergens=[], city="Bengaluru", budget=300)
    c.close()


def test_client_against_the_app(genie):  # noqa: F811
    app_client, llm = genie()
    c = GenieClient("http://testserver")
    c.http = app_client   # TestClient is an httpx.Client
    c.get_eval_token(diet="veg", allergens=["peanut"], city="Bengaluru", budget=300)
    assert c.get("/cart")["items"] == []
    cid = c.new_conversation()
    llm.script(calls(("view_cart", {})), say("Your cart is empty. Want something?"))
    events = list(c.send(cid, "what's in my cart?"))
    kinds = [e for e, _ in events]
    assert kinds[:2] == ["tool_call", "tool_result"] and kinds[-1] == "done"
    assert "".join(d["text"] for e, d in events if e == "text_delta") == "Your cart is empty. Want something?"

    c.token = "not-a-jwt"
    with pytest.raises(GenieError, match="rejected the token"):
        list(c.send(cid, "hi"))
    with pytest.raises(GenieError, match="rejected the token"):
        c.get("/cart")


def test_smoke_resends_once_after_model_unavailable(monkeypatch):
    from scripts import genie_smoke

    busy = [("text_delta", {"text": "busy"}), ("error", {"code": "MODEL_UNAVAILABLE", "message": "busy"}),
            ("done", {"tool_calls": 0, "latency_ms": 10})]
    fine = [("text_delta", {"text": "Hi!"}), ("done", {"tool_calls": 0, "latency_ms": 20})]

    class FakeClient:
        def __init__(self, replies):
            self.replies, self.sent = list(replies), []

        def send(self, cid, text):
            self.sent.append(text)
            return iter(self.replies.pop(0))

    monkeypatch.setattr(genie_smoke, "RETRY_WAIT_SECONDS", 0)
    s = genie_smoke.Scenario("x", "t", {}, FakeClient([busy, fine]))
    turn = s.say("yes")
    assert turn.text == "Hi!" and s.client.sent == ["yes", "yes"] and s.outages == 1
    assert any("[RETRY after MODEL_UNAVAILABLE]" in line for line in s.log)
    assert genie_smoke.totals(s)["latency_ms"] == 30   # both attempts count
    row = genie_smoke.summary_rows([s])[0]
    assert row[1] == "PASS" and row[3] == "1"

    # only one resend: a second outage is counted and the turn is returned as is
    s2 = genie_smoke.Scenario("y", "t", {}, FakeClient([busy, busy, fine]))
    assert s2.say("yes").model_unavailable and s2.outages == 2 and len(s2.client.sent) == 2
