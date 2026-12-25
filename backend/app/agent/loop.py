"""One Genie turn: model -> tool calls (via MCP, place_order via the gate) -> results back
to the model -> repeat until the model answers in plain text.

Yields (event_type, data) tuples for the SSE stream:
  text_delta {text} | tool_call {id, name, args} | tool_result {id, name, ok, summary, error_code?}
  cart {cart} | gate_blocked {reason} | error {code, message}
  done {tool_calls, latency_ms, input_tokens, output_tokens, cost_usd}   (always last)

Everything is stored as messages (user text, raw model content, tool results), so later
turns replay the full history and the gate reads its state from it.
"""
import logging
import time
from collections.abc import AsyncIterator, Callable
from typing import Any

import anyio
from google.genai import types

from app import db as dbmod
from app.agent import gate
from app.agent.mcp_link import ToolOutcome, open_mcp
from app.agent.prompt import SYSTEM_PROMPT
from app.config import get_settings
from app.domain import conversations
from app.llm.gemini import NOT_CONFIGURED, LLMNotConfigured, LLMReply, LLMUnavailable
from app.models import User

logger = logging.getLogger(__name__)
Event = tuple[str, dict]
LLMStream = Callable[..., AsyncIterator[str | LLMReply]]

TIMEOUT_TEXT = "Sorry, that took too long and I had to stop. Please try again."
BUSY_TEXT = "The AI model is busy right now. Please try again in a moment."
LIMIT_TEXT = ("I stopped because I needed too many steps for one message. "
              "Could you tell me a bit more specifically what you'd like?")


# ---------- storage (sync DB work runs on a worker thread) ----------

def _with_user(fn, user_id: str, *args):
    with dbmod.SessionLocal() as db:
        return fn(db, db.get(User, user_id), *args)


async def _db(fn, user_id: str, *args):
    return await anyio.to_thread.run_sync(_with_user, fn, user_id, *args)


# ---------- history <-> Gemini contents ----------

def _model_content(reply: LLMReply) -> types.Content:
    if reply.content is not None:
        return reply.content
    parts = [types.Part(text=reply.text)] if reply.text else []
    parts += [types.Part(function_call=types.FunctionCall(name=c.name, args=c.args, id=c.id))
              for c in reply.function_calls]
    return types.Content(role="model", parts=parts)


def _tool_content(results: list[dict]) -> types.Content:
    return types.Content(role="user", parts=[
        types.Part.from_function_response(
            name=r["name"], id=r.get("id"),
            response={"result": r.get("result")} if r["ok"] else {"error": r.get("error"), "code": r.get("error_code")},
        ) for r in results
    ])


def to_contents(history: list[dict]) -> list[types.Content]:
    out = []
    for m in history:
        if m["role"] == "user":
            out.append(types.Content(role="user", parts=[types.Part(text=m["content"]["text"])]))
        elif m["role"] == "model":
            content = {k: v for k, v in m["content"].items() if k != gate.NOTICE_KEY}
            out.append(types.Content.model_validate(content))
        elif m["role"] == "tool":
            out.append(_tool_content(m["content"]["results"]))
    return out


# ---------- summaries for the UI ----------

def summarize(name: str, outcome: ToolOutcome) -> str:
    if not outcome.ok:
        return (outcome.error or "")[:200]
    r = outcome.result or {}
    if name == "search_restaurants":
        return f"{len(r.get('restaurants', []))} restaurants"
    if name == "get_menu":
        return f"{len(r.get('dishes', []))} dishes at {r.get('restaurant', {}).get('name', '?')}"
    if name in gate.CART_CHANGING_TOOLS or name == "view_cart":
        return f"cart: {sum(i['qty'] for i in r.get('items', []))} items, ₹{r.get('total', 0)}"
    if name == "preview_order":
        return f"preview: ₹{r.get('total')} , ETA {r.get('eta_minutes')} min"
    if name in ("place_order", "track_order", "cancel_order"):
        return f"order {r.get('id')}: {r.get('status')}"
    if name == "get_profile":
        return f"{r.get('diet')}, {r.get('city')}, budget ₹{r.get('budget')}"
    if name == "list_orders":
        return f"{len(r.get('orders', []))} orders"
    return "ok"


def _record(call_id: str | None, name: str, outcome: ToolOutcome, gate_kind: str = "") -> dict:
    rec = {"id": call_id, "name": name, "ok": outcome.ok}
    if outcome.ok:
        rec["result"] = outcome.result
    else:
        rec.update(error_code=outcome.error_code, error=outcome.error)
    if gate_kind:
        rec["gate_kind"] = gate_kind
    return rec


# ---------- the turn ----------

def _caused_by(exc: BaseException, cls: type[BaseException]) -> bool:
    """True if exc is cls, or an exception group (the MCP client's task groups wrap
    errors raised inside open_mcp) containing one."""
    if isinstance(exc, BaseExceptionGroup):
        return exc.subgroup(cls) is not None
    return isinstance(exc, cls)


async def _next(iterator, deadline: float):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    with anyio.fail_after(remaining):
        return await iterator.__anext__()


async def run_turn(*, app, user_id: str, token: str, conversation_id: str, text: str,
                   llm: LLMStream) -> AsyncIterator[Event]:
    s = get_settings()
    started = time.monotonic()
    deadline = started + s.genie_turn_timeout_seconds
    tool_calls = input_tokens = output_tokens = 0

    def done() -> Event:
        cost = (input_tokens * s.gemini_input_price_per_mtok
                + output_tokens * s.gemini_output_price_per_mtok) / 1_000_000
        return "done", {"tool_calls": tool_calls, "latency_ms": int((time.monotonic() - started) * 1000),
                        "input_tokens": input_tokens, "output_tokens": output_tokens,
                        "cost_usd": round(cost, 6)}

    await _db(conversations.add_message, user_id, conversation_id, "user", {"text": text})
    history = await _db(conversations.history, user_id, conversation_id)

    async def save(role: str, content: dict) -> None:
        history.append({"role": role, "content": content})
        await _db(conversations.add_message, user_id, conversation_id, role, content)

    async def save_notice(code: str, text: str) -> None:
        """A message from the loop, not the model (the gate ignores these)."""
        await save("model", {"role": "model", "parts": [{"text": text}], gate.NOTICE_KEY: code})

    pending: list[Any] = []   # function calls of the last model message still awaiting results
    mid_text = False          # the current model call has streamed text the user is reading
    results: list[dict] = []

    async def close_pending(code: str) -> None:
        """Every function call needs a result before the history is replayed."""
        done_ids = len(results)
        for c in pending[done_ids:]:
            results.append({"id": c.id, "name": c.name, "ok": False, "error_code": code,
                            "error": f"{code}: not run, the turn was stopped"})
        if pending:
            await save("tool", {"results": list(results)})
        pending.clear()
        results.clear()

    try:
        async with open_mcp(app, token, s.genie_mcp_url) as link:
            declarations = await link.declarations()
            while True:
                reply: LLMReply | None = None
                mid_text = False
                stream = llm(to_contents(history), tools=declarations, system=SYSTEM_PROMPT)
                try:
                    while True:
                        try:
                            ev = await _next(stream, deadline)
                        except StopAsyncIteration:
                            break
                        if isinstance(ev, str):
                            mid_text = True
                            yield "text_delta", {"text": ev}
                        else:
                            reply = ev
                finally:
                    await stream.aclose()
                mid_text = False
                reply = reply or LLMReply()
                input_tokens += reply.usage.input_tokens
                output_tokens += reply.usage.output_tokens
                await save("model", _model_content(reply).model_dump(mode="json", exclude_none=True))
                if not reply.function_calls:
                    break

                pending[:] = reply.function_calls
                stopped = False
                for fc in reply.function_calls:
                    if tool_calls >= s.genie_max_tool_calls:
                        stopped = True
                        break
                    tool_calls += 1
                    call_id = fc.id or f"call_{tool_calls}"
                    yield "tool_call", {"id": call_id, "name": fc.name, "args": fc.args}

                    gate_kind = ""
                    args = dict(fc.args or {})
                    outcome: ToolOutcome | None = None
                    if fc.name == "place_order":
                        # The gate decides; a blocked call never reaches MCP.
                        so_far = history + [{"role": "tool", "content": {"results": results}}]
                        decision = gate.check_place_order(so_far, args, s.high_value_threshold)
                        if decision.allowed:
                            args["confirm_high_value"] = decision.confirm_high_value
                        else:
                            gate_kind = decision.kind
                            yield "gate_blocked", {"reason": decision.reason}
                            outcome = ToolOutcome(ok=False, error_code=gate.GATE_CODE,
                                                  error=f"{gate.GATE_CODE}: {decision.reason}")
                    if outcome is None:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise TimeoutError
                        with anyio.fail_after(remaining):
                            outcome = await link.call(fc.name, args)

                    results.append(_record(fc.id, fc.name, outcome, gate_kind))
                    event = {"id": call_id, "name": fc.name, "ok": outcome.ok,
                             "summary": summarize(fc.name, outcome)}
                    if not outcome.ok:
                        event["error_code"] = outcome.error_code
                    yield "tool_result", event
                    if outcome.ok and (fc.name in gate.CART_CHANGING_TOOLS or fc.name == "place_order"):
                        cart = await link.call("view_cart", {})
                        if cart.ok:
                            yield "cart", {"cart": cart.result}

                if stopped:
                    await close_pending("TOOL_LIMIT")
                    await save_notice("TOOL_LIMIT", LIMIT_TEXT)
                    yield "text_delta", {"text": LIMIT_TEXT}
                    yield "error", {"code": "TOOL_LIMIT",
                                    "message": f"Stopped after {s.genie_max_tool_calls} tool calls in one turn"}
                    break
                await save("tool", {"results": list(results)})
                pending.clear()
                results.clear()
    except Exception as exc:
        if _caused_by(exc, TimeoutError):
            await close_pending("TIMEOUT")
            await save_notice("TIMEOUT", TIMEOUT_TEXT)
            yield "text_delta", {"text": TIMEOUT_TEXT}
            yield "error", {"code": "TIMEOUT", "message": f"Turn exceeded {s.genie_turn_timeout_seconds}s"}
        elif _caused_by(exc, LLMUnavailable):  # still failing after gemini.py's retries
            logger.warning("Genie turn stopped: model API unavailable")
            await close_pending("NOT_RUN")
            await save_notice("MODEL_UNAVAILABLE", BUSY_TEXT)
            # if the model died mid-sentence, don't glue the notice onto it
            yield "text_delta", {"text": ("\n\n" if mid_text else "") + BUSY_TEXT}
            yield "error", {"code": "MODEL_UNAVAILABLE", "message": BUSY_TEXT}
        elif _caused_by(exc, LLMNotConfigured):
            await close_pending("NOT_RUN")
            yield "error", {"code": "LLM_NOT_CONFIGURED", "message": NOT_CONFIGURED}
        else:  # model API or MCP failure: end the stream cleanly, details in the log
            logger.exception("Genie turn failed")
            await close_pending("NOT_RUN")
            yield "error", {"code": "AGENT_ERROR", "message": "Something went wrong. Please try again."}
    yield done()
