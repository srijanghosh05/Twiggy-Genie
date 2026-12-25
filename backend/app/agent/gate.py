"""The confirmation gate: decides in code whether Genie may call place_order.

Pure functions over the stored conversation messages, so the state can't drift from
what actually happened. The model can't talk its way past this: a blocked call never
reaches MCP. The MCP server's own checks (expiry, owner, cart hash) still apply after.

A place_order call is allowed only if all hold:
  1. there is a successful preview_order in this conversation, and no successful
     cart change (or placed order) after it;
  2. the call's confirmation_id is that preview's id;
  3. the latest user message came after the preview and is an explicit yes;
  4. for a high-value preview, the gate has already blocked once to have the total
     stated, the model then actually told the user (a model message with text was
     stored after the block, not a busy/timeout notice), and the user said yes again
     in a later turn.
confirm_high_value is decided here (true only when 4 passed), never by the model.

An identical re-preview (same items, qty, unit prices and total, no successful cart
change in between) is the same preview: it keeps the turn it was first shown in and
its high-value warning state, but place_order must use the newest confirmation_id.
Any real difference, or any cart change, resets everything.
"""
import re
from dataclasses import dataclass

CART_CHANGING_TOOLS = frozenset({"add_to_cart", "update_cart_item", "remove_from_cart", "clear_cart"})
GATE_CODE = "GATE_BLOCKED"
HIGH_VALUE_KIND = "high_value"
# Model messages the loop writes itself (busy, timeout, tool limit) carry this key;
# they never count as the model having told the user anything.
NOTICE_KEY = "notice"

YES_PHRASES = (
    "yes", "yeah", "yep", "yup", "haan", "confirm", "confirmed", "place it", "go ahead",
    "order it", "ok", "okay", "sure", "yes please", "place the order", "place order",
    "do it", "go for it", "kar do", "order kar do",
)
# Any of these cancels a yes (fail closed): "yes but make it two" is not a yes.
NEGATIONS = (
    "no", "not", "nope", "never", "dont", "don't", "wait", "change", "cancel", "stop", "hold",
    "hold on", "but", "instead", "actually", "remove", "add", "swap", "make it", "nahi", "mat",
)


def _words(text: str) -> list[str]:
    """Lowercase words, punctuation ignored (apostrophes dropped: "don't" -> "dont")."""
    return re.sub(r"[^a-z0-9\s]", " ", text.lower().replace("'", "")).split()


def _has_phrase(words: list[str], phrase: str) -> bool:
    target = _words(phrase)
    n = len(target)
    return any(words[i:i + n] == target for i in range(len(words) - n + 1))


def is_affirmation(text: str) -> bool:
    """Whole words/phrases only, so "no" never matches inside "know" or "nothing"."""
    words = _words(text or "")
    if any(_has_phrase(words, neg) for neg in NEGATIONS):
        return False
    return any(_has_phrase(words, yes) for yes in YES_PHRASES)


@dataclass
class Decision:
    allowed: bool
    confirm_high_value: bool = False
    reason: str = ""
    kind: str = ""  # HIGH_VALUE_KIND when blocked to have the total stated


@dataclass
class _Preview:
    confirmation_id: str
    total: int
    high_value: bool
    turn: int                                  # user turn in which it was first shown
    fingerprint: tuple = ()
    high_value_blocked: bool = False           # blocked for high value; warning not yet delivered
    high_value_warned_turn: int | None = None  # turn in which the model stated the warning


def _fingerprint(result: dict) -> tuple:
    items = tuple(sorted((i.get("dish_id"), i.get("qty"), i.get("unit_price"))
                         for i in result.get("items") or []))
    return items, result.get("total")


def _has_text(content: dict) -> bool:
    """A real model reply the user read: text parts, not thoughts, not a loop notice."""
    if content.get(NOTICE_KEY):
        return False
    return any((p.get("text") or "").strip() and not p.get("thought") for p in content.get("parts", []))


def _scan(messages: list[dict]) -> tuple[_Preview | None, int, str]:
    """Return (current preview, current user turn number, latest user text)."""
    preview: _Preview | None = None
    turn, latest_user = 0, ""
    for m in messages:
        role, content = m["role"], m["content"]
        if role == "user":
            turn += 1
            latest_user = content.get("text", "")
            if preview is not None:
                preview.high_value_blocked = False  # the warning never reached the user
        elif role == "model":
            if preview is not None and preview.high_value_blocked and _has_text(content):
                preview.high_value_blocked = False
                preview.high_value_warned_turn = turn
        elif role == "tool":
            for r in content.get("results", []):
                name, ok = r.get("name"), r.get("ok")
                if ok and name == "preview_order":
                    res = r.get("result") or {}
                    fp = _fingerprint(res)
                    if preview is not None and preview.fingerprint == fp:
                        preview.confirmation_id = res.get("confirmation_id", "")  # same preview, new id
                    else:
                        preview = _Preview(res.get("confirmation_id", ""), res.get("total", 0),
                                           bool(res.get("high_value")), turn, fp)
                elif ok and (name in CART_CHANGING_TOOLS or name == "place_order"):
                    preview = None
                elif (not ok and name == "place_order" and r.get("error_code") == GATE_CODE
                      and r.get("gate_kind") == HIGH_VALUE_KIND and preview is not None):
                    preview.high_value_blocked = True
    return preview, turn, latest_user


def check_place_order(messages: list[dict], args: dict, high_value_threshold: int = 2000) -> Decision:
    preview, turn, latest_user = _scan(messages)
    wait = "Show the user the preview (items, qty, total, ETA), ask 'Shall I place it?' and wait for their yes."
    if preview is None:
        return Decision(False, reason="No current preview (or the cart changed since). Call preview_order, then " + wait)
    if args.get("confirmation_id") != preview.confirmation_id:
        return Decision(False, reason="That confirmation_id is not the latest preview in this conversation. " + wait)
    if turn <= preview.turn:
        return Decision(False, reason="The user hasn't replied to this preview yet. " + wait)
    if not is_affirmation(latest_user):
        return Decision(False, reason="The user's latest message is not an explicit yes. " + wait)
    if preview.high_value:
        if preview.high_value_warned_turn is None or turn <= preview.high_value_warned_turn:
            return Decision(
                False, kind=HIGH_VALUE_KIND,
                reason=(f"High-value order: tell the user the total ₹{preview.total} is above "
                        f"₹{high_value_threshold} and ask them to confirm again. Wait for a new yes."),
            )
        return Decision(True, confirm_high_value=True)
    return Decision(True)
