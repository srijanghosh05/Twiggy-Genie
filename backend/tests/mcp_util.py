"""Drive the real /mcp endpoint in-process: the app's lifespan runs (so the MCP
session manager is up), and the SDK client talks to it over an ASGI transport."""
import re
from contextlib import asynccontextmanager

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

BASE = "http://localhost:8000"
_CODE = re.compile(r"\b([A-Z][A-Z_]{3,}): ")


class Harness:
    def __init__(self, app):
        self.app = app
        self.transport = httpx2.ASGITransport(app=app)

    def http(self, token: str | None = None) -> httpx2.AsyncClient:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return httpx2.AsyncClient(transport=self.transport, base_url=BASE, headers=headers)

    async def token(self, **profile) -> str:
        body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 500, **profile}
        async with self.http() as http:
            r = await http.post("/api/eval/token", json=body)
        assert r.status_code == 200, r.text
        return r.json()["token"]

    @asynccontextmanager
    async def session(self, token: str | None = None):
        async with self.http(token) as http:
            async with streamable_http_client(f"{BASE}/mcp", http_client=http) as (read, write):
                async with ClientSession(read, write) as s:
                    await s.initialize()
                    yield s


@asynccontextmanager
async def started(app):
    async with app.router.lifespan_context(app):
        yield Harness(app)


def ok(result) -> dict:
    assert not result.is_error, result.content[0].text if result.content else result
    return result.structured_content


def error_code(result) -> str:
    assert result.is_error, f"expected a tool error, got {result.structured_content}"
    text = result.content[0].text
    m = _CODE.search(text)
    assert m, text
    return m.group(1)
