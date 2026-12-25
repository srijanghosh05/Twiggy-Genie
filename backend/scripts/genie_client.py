"""Shared HTTP + SSE client for the Genie scripts (genie_chat, genie_smoke).

Talks to a running server over plain HTTP with httpx, like the frontend will.
"""
import json
import os
import sys
from collections.abc import Iterable, Iterator

import httpx

DEFAULT_BASE_URL = "http://localhost:8000"
# A Genie turn can take up to GENIE_TURN_TIMEOUT_SECONDS (90 by default); wait longer than that.
TURN_TIMEOUT = httpx.Timeout(10.0, read=150.0)


class GenieError(Exception):
    """A readable, user-facing failure (server down, token rejected, bad response)."""


# ---------- console ----------

def setup_console() -> None:
    """UTF-8 output (so ₹ and arrows print in Windows PowerShell) and ANSI colours."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if os.name == "nt":
        os.system("")  # enables ANSI escape processing in the Windows console


class Style:
    def __init__(self, enabled: bool | None = None):
        """Colours on by default only when printing to a terminal."""
        self.enabled = sys.stdout.isatty() if enabled is None else enabled

    def _wrap(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text

    def dim(self, t): return self._wrap("2", t)
    def green(self, t): return self._wrap("32", t)
    def red(self, t): return self._wrap("31", t)
    def bold_red(self, t): return self._wrap("1;31", t)
    def yellow(self, t): return self._wrap("1;33", t)
    def cyan(self, t): return self._wrap("36", t)


PLAIN = Style(enabled=False)


def mask(token: str) -> str:
    return f"{token[:8]}…" if token else "(none)"


# ---------- SSE ----------

def parse_sse(lines: Iterable[str]) -> Iterator[tuple[str, dict]]:
    """Yield (event, data) from text/event-stream lines (without their newlines)."""
    event, data = "message", []
    for line in lines:
        if line == "":
            if data:
                yield event, json.loads("\n".join(data))
            event, data = "message", []
        elif line.startswith(":"):
            continue
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip(" "))
    if data:
        yield event, json.loads("\n".join(data))


# ---------- formatting ----------

def fmt_args(args: dict | None, limit: int = 120) -> str:
    text = ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in (args or {}).items())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def fmt_cart(cart: dict | None) -> str:
    cart = cart or {}
    items = cart.get("items") or []
    if not items:
        return "cart: empty"
    lines = ", ".join(f"{i['name']} × {i['qty']}" for i in items)
    where = (cart.get("restaurant") or {}).get("name")
    return f"cart: {lines} · ₹{cart.get('total', 0)}" + (f" ({where})" if where else "")


def fmt_preview(p: dict | None) -> str:
    """The terminal's version of the app's preview card (Genie no longer lists the items itself)."""
    p = p or {}
    items = ", ".join(f"{i['name']} × {i['qty']}" for i in p.get("items") or [])
    where = (p.get("restaurant") or {}).get("name")
    line = f"PREVIEW: {items} · ₹{p.get('total', 0)} · ETA {p.get('eta_minutes')} min" + (f" ({where})" if where else "")
    if p.get("high_value"):
        line += " · HIGH VALUE"
    if p.get("over_budget"):
        line += f" · over budget ₹{p.get('budget')}"
    return line


def fmt_done(d: dict) -> str:
    return (f"[{d.get('tool_calls', 0)} tools · {d.get('latency_ms', 0) / 1000:.1f}s · "
            f"{d.get('input_tokens', 0):,} in / {d.get('output_tokens', 0):,} out tokens · "
            f"${d.get('cost_usd', 0):.4f}]")


def render(event: str, data: dict, style: Style = PLAIN) -> str | None:
    """One display line for an event; None for text_delta (printed inline by the caller)."""
    if event == "text_delta":
        return None
    if event == "tool_call":
        return style.dim(f"→ {data.get('name')}({fmt_args(data.get('args'))})")
    if event == "tool_result":
        if data.get("ok"):
            return style.green(f"✓ {data.get('name')}: {data.get('summary', '')}")
        return style.red(f"✗ {data.get('name')}: {data.get('error_code', '')} {data.get('summary', '')}")
    if event == "cart":
        return style.cyan(fmt_cart(data.get("cart")))
    if event == "preview":
        return style.cyan(fmt_preview(data.get("preview")))
    if event == "gate_blocked":
        return style.yellow(f"GATE BLOCKED: {data.get('reason', '')}")
    if event == "done":
        return style.dim(fmt_done(data))
    if event == "error":
        return style.bold_red(f"ERROR {data.get('code', '')}: {data.get('message', '')}")
    return style.dim(f"{event}: {json.dumps(data, ensure_ascii=False)}")


# ---------- HTTP ----------

class GenieClient:
    def __init__(self, base_url: str = DEFAULT_BASE_URL, token: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.http = httpx.Client(base_url=self.base_url, timeout=TURN_TIMEOUT)

    def close(self) -> None:
        self.http.close()

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def _request(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            r = self.http.request(method, path, headers=self._headers(), **kw)
        except httpx.ConnectError:
            raise GenieError(f"Can't reach {self.base_url}. Is the server running "
                             f"(uvicorn app.main:app --port 8000)?") from None
        except httpx.TimeoutException:
            raise GenieError(f"{method} {path} timed out") from None
        self._check(r, method, path)
        return r

    @staticmethod
    def _check(r: httpx.Response, method: str, path: str) -> None:
        if r.status_code == 401:
            raise GenieError("The server rejected the token (401). Drop --token to get a fresh test user.")
        if r.status_code >= 400:
            try:
                err = r.json().get("error") or r.json()
            except ValueError:
                err = r.text[:200]
            raise GenieError(f"{method} {path} failed ({r.status_code}): {err}")

    def get_eval_token(self, *, diet: str, allergens: list[str], city: str, budget: int | None = None) -> str:
        """Fresh eval user; budget None leaves the server's default."""
        body = {"diet": diet, "allergens": allergens, "city": city}
        if budget is not None:
            body["budget"] = budget
        self.token = self._request("POST", "/api/eval/token", json=body).json()["token"]
        return self.token

    def get(self, path: str):
        return self._request("GET", path).json()

    def new_conversation(self) -> str:
        return self._request("POST", "/api/genie/conversations").json()["id"]

    def send(self, conversation_id: str, text: str) -> Iterator[tuple[str, dict]]:
        """Post a message and yield its SSE events as they arrive."""
        path = f"/api/genie/conversations/{conversation_id}/messages"
        try:
            with self.http.stream("POST", path, json={"text": text}, headers=self._headers()) as r:
                if r.status_code >= 400:
                    r.read()
                    self._check(r, "POST", path)
                yield from parse_sse(r.iter_lines())
        except httpx.ConnectError:
            raise GenieError(f"Can't reach {self.base_url}. Is the server running?") from None
        except httpx.TimeoutException:
            raise GenieError("The server stopped sending events (read timeout).") from None
