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
    same_turn = base + [tool(hv_block())]
    assert not check_place_order(same_turn, {"confirmation_id": "c1"}).allowed
    # a later non-yes is blocked, a later yes passes with confirm_high_value set by the gate
    assert not check_place_order(same_turn + [user("hmm")], {"confirmation_id": "c1"}).allowed
    d = check_place_order(same_turn + [user("yes, go ahead")], {"confirmation_id": "c1"})
    assert d.allowed and d.confirm_high_value


def test_high_value_warning_is_reset_by_a_new_preview():
    msgs = [user("a"), tool(preview(total=2600, high_value=True)), user("yes"), tool(hv_block()),
            user("b"), tool(preview("c2", total=2700, high_value=True)), user("yes")]
    d = check_place_order(msgs, {"confirmation_id": "c2"})
    assert not d.allowed and d.kind == gate.HIGH_VALUE_KIND
