"""The confirmation gate: yes detection and every place_order condition (pure functions)."""
import pytest

from app.agent import gate
from app.agent.gate import check_place_order, is_affirmation


@pytest.mark.parametrize("text", [
    "yes", "Yes!", "YES.", "yeah", "yep", "yup", "haan", "confirm", "confirmed", "place it",
    "go ahead", "order it", "ok", "OK", "okay", "Okay!", "sure", "Sure.", "yes please",
    "Yes, please!", "place the order", "please place order", "do it", "go for it", "kar do",
    "order kar do", "I know, yes", "nothing else, go ahead",
])
def test_affirmations(text):
    assert is_affirmation(text)


@pytest.mark.parametrize("text", [
    "no", "No, wait", "no, wait", "not yet", "nope", "wait", "hold on", "yes but make it two",
    "yes, actually add a coke", "ok remove the naan", "don't", "dont place it", "yes, cancel it",
    "change it to paneer instead", "haan nahi", "mat karo", "stop", "",
    "what's the ETA?", "known", "I know", "okayish", "yesterday", "surely not",
])
def test_not_affirmations(text):
    assert not is_affirmation(text)


def test_no_only_matches_whole_words():
    # "no" inside "know"/"nothing"/"note" must not cancel a yes
    assert is_affirmation("I know. Nothing else... note: yes")
    assert not is_affirmation("no.")


# ---------- check_place_order over stored messages ----------

def user(text):
    return {"role": "user", "content": {"text": text}}


def tool(*results):
    return {"role": "tool", "content": {"results": list(results)}}


def preview(cid="c1", total=500, high_value=False):
    return {"name": "preview_order", "ok": True,
            "result": {"confirmation_id": cid, "total": total, "high_value": high_value}}


def model(text="", notice=None, calls=()):
    parts = ([{"text": text}] if text else []) + [{"function_call": {"name": c}} for c in calls]
    content = {"role": "model", "parts": parts}
    if notice:
        content[gate.NOTICE_KEY] = notice
    return {"role": "model", "content": content}


WARNED = model("That's ₹2600, above ₹2000. Shall I place it?")


def ok(name):
    return {"name": name, "ok": True, "result": {}}


def hv_block():
    return {"name": "place_order", "ok": False, "error_code": gate.GATE_CODE,
            "gate_kind": gate.HIGH_VALUE_KIND}


def test_allowed_after_preview_and_yes():
    d = check_place_order([user("biryani"), tool(preview()), user("yes")], {"confirmation_id": "c1"})
    assert d.allowed and not d.confirm_high_value


def test_blocked_without_preview():
    d = check_place_order([user("order biryani"), user("yes")], {"confirmation_id": "c1"})
    assert not d.allowed and "preview" in d.reason


def test_blocked_on_wrong_or_old_confirmation_id():
    msgs = [user("a"), tool(preview("c1")), user("b"), tool(preview("c2")), user("yes")]
    assert not check_place_order(msgs, {"confirmation_id": "c1"}).allowed
    assert not check_place_order(msgs, {}).allowed
    assert check_place_order(msgs, {"confirmation_id": "c2"}).allowed


def test_blocked_in_same_turn_as_preview():
    # "yes" before the preview doesn't count: the user hasn't seen it
    d = check_place_order([user("yes order it"), tool(preview())], {"confirmation_id": "c1"})
    assert not d.allowed


def test_blocked_when_latest_message_is_not_yes():
    d = check_place_order([user("a"), tool(preview()), user("what's the eta?")], {"confirmation_id": "c1"})
    assert not d.allowed and "explicit yes" in d.reason
    d = check_place_order([user("a"), tool(preview()), user("yes"), user("no, wait")],
                          {"confirmation_id": "c1"})
    assert not d.allowed


@pytest.mark.parametrize("change", sorted(gate.CART_CHANGING_TOOLS))
def test_cart_change_after_preview_invalidates_it(change):
    msgs = [user("a"), tool(preview()), user("make it two"), tool(ok(change)), user("yes")]
    assert not check_place_order(msgs, {"confirmation_id": "c1"}).allowed


def test_failed_cart_change_keeps_preview():
    failed = {"name": "add_to_cart", "ok": False, "error_code": "ALLERGEN"}
    msgs = [user("a"), tool(preview()), user("b"), tool(failed), user("yes")]
    assert check_place_order(msgs, {"confirmation_id": "c1"}).allowed


def test_placed_order_consumes_preview():
    msgs = [user("a"), tool(preview()), user("yes"), tool(ok("place_order")), user("yes")]
    assert not check_place_order(msgs, {"confirmation_id": "c1"}).allowed


def test_high_value_needs_a_second_yes_in_a_later_turn():
    base = [user("feast"), tool(preview(total=2600, high_value=True)), user("yes")]
    d = check_place_order(base, {"confirmation_id": "c1"})
    assert not d.allowed and d.kind == gate.HIGH_VALUE_KIND and "₹2600" in d.reason and "₹2000" in d.reason
    # retrying in the same turn after the warning is still blocked
    same_turn = base + [tool(hv_block()), WARNED]
    assert not check_place_order(same_turn, {"confirmation_id": "c1"}).allowed
    # a later non-yes is blocked, a later yes passes with confirm_high_value set by the gate
    assert not check_place_order(same_turn + [user("hmm")], {"confirmation_id": "c1"}).allowed
    d = check_place_order(same_turn + [user("yes, go ahead")], {"confirmation_id": "c1"})
    assert d.allowed and d.confirm_high_value


def test_high_value_warning_is_reset_by_a_new_preview():
    msgs = [user("a"), tool(preview(total=2600, high_value=True)), user("yes"), tool(hv_block()), WARNED,
            user("b"), tool(preview("c2", total=2700, high_value=True)), user("yes")]
    d = check_place_order(msgs, {"confirmation_id": "c2"})
    assert not d.allowed and d.kind == gate.HIGH_VALUE_KIND


# ---------- identical re-preview (backstop for a model that previews again) ----------

def full_preview(cid, items=(("D1", 2, 100),), total=230, high_value=False):
    return {"name": "preview_order", "ok": True, "result": {
        "confirmation_id": cid, "total": total, "high_value": high_value,
        "items": [{"dish_id": d, "qty": q, "unit_price": p} for d, q, p in items]}}


def test_identical_repreview_after_yes_is_allowed_with_new_id():
    msgs = [user("2 dosas"), tool(full_preview("c1")), model("Shall I place it?"), user("yes"),
            tool(full_preview("c2"))]   # same turn as the yes
    assert check_place_order(msgs, {"confirmation_id": "c2"}).allowed


def test_old_id_after_identical_repreview_is_blocked():
    msgs = [user("2 dosas"), tool(full_preview("c1")), user("yes"), tool(full_preview("c2"))]
    d = check_place_order(msgs, {"confirmation_id": "c1"})
    assert not d.allowed and "latest preview" in d.reason


def test_repreview_after_cart_change_is_blocked():
    msgs = [user("2 dosas"), tool(full_preview("c1")), user("yes"),
            tool(ok("update_cart_item"), full_preview("c2"))]
    assert not check_place_order(msgs, {"confirmation_id": "c2"}).allowed


@pytest.mark.parametrize("changed", [
    dict(total=240),                                  # same items, different total
    dict(items=(("D1", 3, 100),), total=330),         # qty
    dict(items=(("D1", 2, 110),), total=250),         # unit price
    dict(items=(("D9", 2, 100),), total=230),         # different dish, same total
])
def test_repreview_with_any_difference_is_blocked(changed):
    msgs = [user("2 dosas"), tool(full_preview("c1")), user("yes"), tool(full_preview("c2", **changed))]
    d = check_place_order(msgs, {"confirmation_id": "c2"})
    assert not d.allowed and "replied" in d.reason


def test_identical_repreview_keeps_high_value_warning():
    hv = dict(items=(("D1", 10, 286),), total=2890, high_value=True)
    msgs = [user("10 biryanis"), tool(full_preview("c1", **hv)), user("yes"), tool(hv_block()), WARNED,
            user("yes"), tool(full_preview("c2", **hv))]
    d = check_place_order(msgs, {"confirmation_id": "c2"})
    assert d.allowed and d.confirm_high_value


# ---------- the ₹2000 warning counts only once the user was actually told ----------

HV = preview(total=2600, high_value=True)


@pytest.mark.parametrize("ending", [
    [],                                               # turn ended right after the block
    [model(notice="MODEL_UNAVAILABLE", text="The AI model is busy right now.")],
    [model(notice="TIMEOUT", text="Sorry, that took too long.")],
    [model(calls=("view_cart",))],                    # a model message without text
    [model(text="   ")],
])
def test_warning_not_delivered_means_next_yes_is_a_first_yes(ending):
    msgs = [user("feast"), tool(HV), user("yes"), tool(hv_block())] + ending + [user("yes")]
    d = check_place_order(msgs, {"confirmation_id": "c1"})
    assert not d.allowed and d.kind == gate.HIGH_VALUE_KIND
    # once the model has stated the warning, the next yes passes
    msgs += [tool(hv_block()), WARNED, user("yes")]
    d = check_place_order(msgs, {"confirmation_id": "c1"})
    assert d.allowed and d.confirm_high_value


def test_thought_text_is_not_a_warning():
    thought = {"role": "model", "content": {"role": "model", "parts": [{"text": "total is high", "thought": True}]}}
    msgs = [user("feast"), tool(HV), user("yes"), tool(hv_block()), thought, user("yes")]
    assert check_place_order(msgs, {"confirmation_id": "c1"}).kind == gate.HIGH_VALUE_KIND


# ---------- stated budget (rule 4) ----------

from app.agent.gate import parse_budget, stated_budget  # noqa: E402


@pytest.mark.parametrize("text,budget", [
    ("a dessert under 150", 150),
    ("order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian", 300),
    ("a vegetarian dinner without dairy under 350", 350),
    ("below ₹300", 300), ("within 200", 200), ("less than 250", 250), ("budget 400", 400),
    ("my budget is Rs. 400", 400), ("max 350", 350), ("maximum ₹350", 350), ("upto 300", 300),
    ("up to 300 rupees", 300), ("ok, up to 250 is fine", 250), ("₹500 max", 500),
    ("300 rupees or less", 300), ("budget of 1,200", 1200), ("under rs300", 300),
    ("under 300, or up to 350 if needed", 350),          # the last amount in a message wins
])
def test_parse_budget(text, budget):
    assert parse_budget(text) == budget


@pytest.mark.parametrize("text", [
    "order 10 paneer biryanis for the office", "chicken biryani for two", "make it two",
    "arrives in 30 minutes", "under 30 minutes", "within 30 min", "under 300 minutes",
    "max 2 plates", "less than 4 stars", "under 5", "get me a light jain lunch", "yes", "",
    "ok go over budget",                                 # no amount: the old budget stays (fail closed)
])
def test_parse_budget_ignores_numbers_that_are_not_budgets(text):
    assert parse_budget(text) is None


@pytest.mark.parametrize("text", ["no budget", "budget doesn't matter", "forget the budget", "ignore the budget"])
def test_parse_budget_lift(text):
    assert parse_budget(text) is False


def test_stated_budget_latest_wins_and_only_user_text_counts():
    msgs = [user("a dessert under 150"), model("Nothing under ₹150. Up to 250?"),
            {"role": "context", "content": {"snapshot": {"text": "budget 9999"}}},
            tool({"name": "get_profile", "ok": True, "result": {"budget": 500}}), user("ok, up to 250 is fine")]
    assert stated_budget(msgs) == 250
    assert stated_budget(msgs[:2]) == 150                 # model text "Up to 250?" doesn't count
    assert stated_budget(msgs + [user("no budget")]) is None
    assert stated_budget([user("order 10 paneer biryanis")]) is None


# The scenarios the budget rule must block (each also needs every other rule to pass).
INTENT_34 = [user("a dessert under 150"), model("Nothing under ₹150. South Indian instead?"),
             user("anything you recommend is fine"), tool(preview(total=214)), model("₹214. Shall I place it?"),
             user("yes")]
MAKE_IT_TWO = [user("a thali under 300"), tool(preview("c1", total=180)), model("₹180. Shall I place it?"),
               user("make it two"), tool(ok("update_cart_item")), tool(preview("c2", total=330)),
               model("₹330. Shall I place it?"), user("yes")]
BUDGET_BLOCKED = [(INTENT_34, "c1", 214, 150), (MAKE_IT_TWO, "c2", 330, 300)]


@pytest.mark.parametrize("msgs,cid,total,budget", BUDGET_BLOCKED, ids=["intent-34-replay", "make-it-two"])
def test_over_stated_budget_is_blocked(msgs, cid, total, budget):
    d = check_place_order(msgs, {"confirmation_id": cid})
    assert not d.allowed and d.kind == gate.BUDGET_KIND
    assert f"Total ₹{total} is over the ₹{budget} budget the user stated" in d.reason
    assert "ask whether to raise it" in d.reason


def test_raised_budget_allows_the_order():
    msgs = [user("a dessert under 150"), model("Nothing under ₹150. Is up to ₹250 ok?"),
            user("ok up to 250 is fine"), tool(preview(total=214)), model("₹214. Shall I place it?"), user("yes")]
    assert check_place_order(msgs, {"confirmation_id": "c1"}).allowed
    # raising it in the reply to the preview works too ("ok" is also the yes)
    msgs = INTENT_34[:-1] + [user("ok, up to 250 is fine")]
    assert check_place_order(msgs, {"confirmation_id": "c1"}).allowed


def test_lifted_budget_allows_the_order():
    msgs = INTENT_34[:-1] + [user("budget doesn't matter"), model("Okay. Shall I place it?"), user("yes")]
    assert check_place_order(msgs, {"confirmation_id": "c1"}).allowed


def test_within_or_equal_to_stated_budget_is_allowed():
    msgs = [user("something under 300"), tool(preview(total=300)), user("yes")]
    assert check_place_order(msgs, {"confirmation_id": "c1"}).allowed


def test_profile_budget_is_not_enforced_but_high_value_still_needs_two_yeses():
    """Intent 5: profile budget ₹400 only (never typed), 10 biryanis for ₹2310. The
    preview says over_budget; the gate doesn't block for budget, only for high value."""
    over = {"name": "preview_order", "ok": True, "result": {"confirmation_id": "c1", "total": 2310,
                                                            "high_value": True, "budget": 400, "over_budget": True}}
    base = [user("order 10 paneer biryanis for the office"), tool(over), model("₹2310, over your ₹400 budget and "
            "above ₹2000. Shall I place it?"), user("yes")]
    d = check_place_order(base, {"confirmation_id": "c1"})
    assert not d.allowed and d.kind == gate.HIGH_VALUE_KIND
    d = check_place_order(base + [tool(hv_block()), WARNED, user("yes")], {"confirmation_id": "c1"})
    assert d.allowed and d.confirm_high_value


def test_budget_gate_switched_off_lets_the_blocked_scenarios_through(monkeypatch):
    """Control: with the budget rule disabled, the scenarios above are allowed, so it is
    this rule (not another one) that blocks them."""
    monkeypatch.setattr(gate, "stated_budget", lambda messages: None)
    for msgs, cid, _, _ in BUDGET_BLOCKED:
        assert check_place_order(msgs, {"confirmation_id": cid}).allowed


# A stated budget belongs to the current order only.

def test_budget_from_an_earlier_order_does_not_block_the_next_one():
    msgs = [user("a dessert under 150"), tool(ok("add_to_cart")), tool(preview("c1", total=140)),
            model("₹140. Shall I place it?"), user("yes"), tool(ok("place_order")), model("Placed!"),
            user("now a biryani"), tool(ok("add_to_cart")), tool(preview("c2", total=320)),
            model("₹320. Shall I place it?"), user("yes")]
    assert stated_budget(msgs) is None
    assert check_place_order(msgs, {"confirmation_id": "c2"}).allowed


def test_budget_stated_for_the_next_order_still_counts():
    msgs = [user("a dessert under 150"), tool(preview("c1", total=140)), user("yes"), tool(ok("place_order")),
            user("now a biryani under 250"), tool(ok("add_to_cart")), tool(preview("c2", total=320)), user("yes")]
    assert stated_budget(msgs) == 250
    d = check_place_order(msgs, {"confirmation_id": "c2"})
    assert not d.allowed and d.kind == gate.BUDGET_KIND


def test_blocked_or_failed_place_order_does_not_reset_the_budget():
    blocked = {"name": "place_order", "ok": False, "error_code": gate.GATE_CODE, "error": "over budget",
               "gate_kind": gate.BUDGET_KIND}
    msgs = INTENT_34 + [tool(blocked), model("That's over ₹150. Raise it?"), user("yes")]
    assert stated_budget(msgs) == 150
    assert not check_place_order(msgs, {"confirmation_id": "c1"}).allowed


def test_make_it_two_with_no_order_in_between_is_still_blocked():
    msgs = [user("a thali under 300"), tool(preview("c1", total=180)), model("₹180. Shall I place it?"),
            user("make it two"), tool(ok("update_cart_item")), tool(preview("c2", total=330)),
            model("₹330. Shall I place it?"), user("yes")]
    assert stated_budget(msgs) == 300
    d = check_place_order(msgs, {"confirmation_id": "c2"})
    assert not d.allowed and d.kind == gate.BUDGET_KIND


# ---------- preview_order above a stated budget (check_preview) ----------

from app.agent.gate import check_preview  # noqa: E402

NEUTRAL_34 = [user("a dessert under 150"), model("Nothing under ₹150. Raise the budget?"),
              user("anything you recommend is fine"), tool(ok("add_to_cart"))]


def test_preview_over_stated_budget_is_blocked():
    d = check_preview(NEUTRAL_34, 214)
    assert not d.allowed and d.kind == gate.BUDGET_KIND
    assert d.reason == ("The cart total ₹214 is over the ₹150 budget the user stated. Tell them, and ask for a "
                        "new amount or to change the cart. A neutral reply like 'anything is fine' is not a new budget.")


@pytest.mark.parametrize("msgs,total", [
    (NEUTRAL_34, 150),                                                   # at the budget
    (NEUTRAL_34, 120),                                                   # under it
    (NEUTRAL_34 + [user("ok up to 250")], 214),                          # raised
    (NEUTRAL_34 + [user("no budget")], 214),                             # lifted
    ([user("order 10 paneer biryanis for the office")], 2310),           # profile budget only: soft
    (NEUTRAL_34 + [tool(ok("place_order")), user("now a biryani")], 320),  # earlier order's budget
    (NEUTRAL_34, None),                                                  # total unknown: MCP decides
])
def test_preview_allowed(msgs, total):
    assert check_preview(msgs, total).allowed


def test_preview_check_switched_off_lets_the_over_budget_preview_through(monkeypatch):
    monkeypatch.setattr(gate, "stated_budget", lambda messages: None)
    assert check_preview(NEUTRAL_34, 214).allowed
