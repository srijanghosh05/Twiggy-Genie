"""The confirmation gate: decides in code whether Genie may call place_order.

Pure functions over the stored conversation messages, so the state can't drift from
what actually happened. The model can't talk its way past this: a blocked call never
reaches MCP. The MCP server's own checks (expiry, owner, cart hash) still apply after.

A place_order call is allowed only if all hold:
  1. there is a successful preview_order in this conversation, and no successful
     cart change (or placed order) after it;
  2. the call's confirmation_id is that preview's id;
  3. the latest user message came after the preview and is an explicit yes;
  4. the preview's total is within the latest budget the user stated in their own
     messages ("under 150", "up to 250 is fine", ...), if they stated one. The
     profile budget is not enforced here: it stays a soft default (over_budget);
  5. for a high-value preview, the gate has already blocked once to have the total
     stated, the model then actually told the user (a model message with text was
     stored after the block, not a busy/timeout notice), and the user said yes again
     in a later turn.
confirm_high_value is decided here (true only when 5 passed), never by the model.

preview_order is checked too (check_preview): a cart total above the stated budget is
blocked before MCP, so the model never gets a confirmation for it.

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
BUDGET_KIND = "budget"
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


# ---------- budgets stated by the user ----------

_RUPEE = r"(?:₹|rs\.?|inr|rupees?)?"
_AMOUNT = r"(\d{1,3}(?:,\d{3})+|\d+)\b"
# A number followed by one of these is a time, a count or a quantity, not money.
_NOT_MONEY = (r"(?!\s*(?:min|mins|minutes?|hrs?|hours?|km|kms|people|persons?|ppl|pax|items?|"
              r"pieces?|pcs|plates?|portions?|servings?|kg|g|gm|grams?|ml|litres?|%|percent|stars?))")
_LIMIT_WORDS = (r"under|below|within|less\s+than|lesser\s+than|cheaper\s+than|no\s+more\s+than|"
                r"not\s+more\s+than|at\s+most|max(?:imum)?|up\s*to|upto|budget(?:\s+(?:of|is))?")
_BEFORE = re.compile(rf"\b(?:{_LIMIT_WORDS})\s*:?\s*{_RUPEE}\s*{_AMOUNT}{_NOT_MONEY}", re.I)
_AFTER = re.compile(rf"{_RUPEE}\s*{_AMOUNT}\s*(?:₹|rs\.?|rupees?|/-)?\s*"
                    rf"(?:max(?:imum)?|budget|or\s+less|tops)\b", re.I)
_LIFT = re.compile(r"\b(?:no|any|forget(?:\s+the)?|ignore(?:\s+the)?)\s+(?:budget|price\s+limit)\b|"
                   r"\b(?:budget|price)\s+(?:does\s*n.?t|doesnt|dont|don.?t)\s+matter\b", re.I)
MIN_BUDGET = 30  # below the delivery fee a number can't be an order budget ("max 2", "under 5")


def parse_budget(text: str) -> int | None | bool:
    """The budget stated in one user message: the last amount after "under", "below",
    "within", "less than", "max", "budget", "up to" (or before "max", "budget", "or
    less"), with optional ₹/rs/rupees. None if the message states no budget, False if
    it lifts the budget ("no budget", "budget doesn't matter")."""
    text = text or ""
    found: list[tuple[int, int]] = []
    for rx in (_BEFORE, _AFTER):
        for m in rx.finditer(text):
            value = int(m.group(1).replace(",", ""))
            if value >= MIN_BUDGET:
                found.append((m.start(), value))
    lift = _LIFT.search(text)
    if lift and (not found or lift.start() > max(found)[0]):
        return False
    return max(found)[1] if found else None


def stated_budget(messages: list[dict]) -> int | None:
    """The latest budget the user stated in their own messages for the current order,
    or None. Only messages after the last successful place_order count, so a budget for
    an earlier order doesn't block a later one in the same chat. A later message
    overrides an earlier one, so the user can raise (or lift) it."""
    budget: int | None = None
    for m in messages:
        if m["role"] == "tool":
            if any(r.get("ok") and r.get("name") == "place_order" for r in m["content"].get("results", [])):
                budget = None  # that order is done; its budget goes with it
            continue
        if m["role"] != "user":
            continue
        parsed = parse_budget(m["content"].get("text", ""))
        if parsed is False:
            budget = None
        elif parsed is not None:
            budget = parsed
    return budget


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


def check_preview(messages: list[dict], cart_total: int | None) -> Decision:
    """preview_order is allowed unless the cart total is above the budget the user stated
    for the current order (stated_budget). Blocking here means no confirmation reaches the
    model and no preview card reaches the UI. The profile budget is never enforced (the
    preview reports it as over_budget)."""
    budget = stated_budget(messages)
    if budget is None or cart_total is None or cart_total <= budget:
        return Decision(True)
    return Decision(False, kind=BUDGET_KIND, reason=(
        f"The cart total ₹{cart_total} is over the ₹{budget} budget the user stated. Tell them, and ask "
        f"for a new amount or to change the cart. A neutral reply like 'anything is fine' is not a new budget."))


def check_place_order(messages: list[dict], args: dict, high_value_threshold: int = 2000) -> Decision:
    preview, turn, latest_user = _scan(messages)
    wait = "Show the user the preview (items, qty, total, ETA), ask 'Shall I place it?' and wait for their yes."
    if preview is None:
        return Decision(False, reason="No current preview (or the cart changed since). Call preview_order, then " + wait)
    if args.get("confirmation_id") != preview.confirmation_id:
        return Decision(False, reason="That confirmation_id is not the latest preview in this conversation. " + wait)
    budget = stated_budget(messages)
    if budget is not None and preview.total > budget:
        return Decision(False, kind=BUDGET_KIND, reason=(
            f"Total ₹{preview.total} is over the ₹{budget} budget the user stated; tell them and ask "
            f"whether to raise it. Only a new amount from the user (\"up to 250 is fine\") or \"no "
            f"budget\" lifts it; until then, don't order."))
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
