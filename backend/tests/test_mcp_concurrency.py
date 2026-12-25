"""Guard: a slow MCP tool (slow database, connect-retry waits) must not freeze the
event loop. Our tools are sync functions; mcp 2.4 runs sync tools in a worker thread
(anyio.to_thread.run_sync in mcp/server/mcpserver/utilities/func_metadata.py).

Two concurrent tool calls: one blocks for 2 s in sync code, the other must finish
without waiting, and an event-loop heartbeat must keep ticking. A control test runs
the same measurement with sync tools forced onto the event loop, to show it would
catch a freeze if an SDK upgrade changed this."""
import functools
import threading
import time

import anyio
import pytest

from app.domain import cart
from tests.mcp_util import ok, started

pytestmark = pytest.mark.anyio
BLOCK_SECONDS = 2.0


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(seeded_db, settings_env):
    from app.main import create_app

    return create_app()


async def measure(app, monkeypatch) -> dict:
    """Run a 2 s blocking view_cart and a get_profile concurrently; return timings,
    the longest event-loop heartbeat gap and the threads involved."""
    real_get_cart = cart.get_cart
    out: dict = {"loop_thread": threading.get_ident()}

    def slow_get_cart(db, user):
        out["tool_thread"] = threading.get_ident()
        time.sleep(BLOCK_SECONDS)          # stands in for a slow DB or the connect retry's waits
        return real_get_cart(db, user)

    monkeypatch.setattr(cart, "get_cart", slow_get_cart)

    async with started(app) as h:
        slow_token, fast_token = await h.token(), await h.token()
        gaps: list[float] = []
        stop = anyio.Event()

        async def heartbeat():
            last = time.monotonic()
            while not stop.is_set():
                await anyio.sleep(0.05)
                now = time.monotonic()
                gaps.append(now - last)
                last = now

        async def slow_call():
            async with h.session(slow_token) as s:
                t0 = time.monotonic()
                assert ok(await s.call_tool("view_cart", {}))["items"] == []
                out["slow"] = time.monotonic() - t0

        async def fast_call():
            async with h.session(fast_token) as s:
                await anyio.sleep(0.3)      # let the slow call get into its blocking part first
                t0 = time.monotonic()
                assert ok(await s.call_tool("get_profile", {}))["city"] == "Bengaluru"
                out["fast"] = time.monotonic() - t0
                out["fast_done_at"] = time.monotonic() - started_at

        started_at = time.monotonic()
        async with anyio.create_task_group() as tg:
            tg.start_soon(heartbeat)
            async with anyio.create_task_group() as calls:
                calls.start_soon(slow_call)
                calls.start_soon(fast_call)
            stop.set()
    out["max_gap"] = max(gaps)
    return out


async def test_a_blocking_tool_does_not_block_other_calls(app, monkeypatch):
    m = await measure(app, monkeypatch)
    print({k: round(v, 2) if isinstance(v, float) else v for k, v in m.items() if "thread" not in k},
          "worker thread" if m["tool_thread"] != m["loop_thread"] else "event loop thread")
    assert m["slow"] >= BLOCK_SECONDS                        # the block really happened
    assert m["tool_thread"] != m["loop_thread"]              # sync tool ran in a worker thread
    assert m["fast"] < 1.0, m                                # the other call didn't wait for it
    assert m["fast_done_at"] < BLOCK_SECONDS, m
    assert m["max_gap"] < 1.0, f"event loop froze for {m['max_gap']:.2f}s"


async def test_control_the_measurement_detects_a_tool_run_on_the_event_loop(app, monkeypatch):
    """Force sync tools onto the event loop (as if the SDK called them inline): the
    same measurement must then see the freeze, so the guard above can fail."""
    from mcp.server.mcpserver.utilities import func_metadata

    async def inline_run_sync(fn, *args, **kwargs):
        return fn(*args)

    monkeypatch.setattr(func_metadata.anyio.to_thread, "run_sync", inline_run_sync)
    m = await measure(app, monkeypatch)
    print({k: round(v, 2) if isinstance(v, float) else v for k, v in m.items() if "thread" not in k},
          "worker thread" if m["tool_thread"] != m["loop_thread"] else "event loop thread")
    assert m["tool_thread"] == m["loop_thread"]
    assert m["max_gap"] >= BLOCK_SECONDS * 0.8, m
    assert m["fast"] >= 1.0 or m["fast_done_at"] >= BLOCK_SECONDS, m
