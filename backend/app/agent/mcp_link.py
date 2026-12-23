"""Genie's connection to Twiggy: the MCP Python SDK client over Streamable HTTP, sending
the logged-in user's JWT, against our own /mcp. Genie never calls app.domain directly.

By default the HTTP goes in-process (httpx2.ASGITransport into the running app): the
same /mcp route, auth and server object, with no socket or port to configure. Set
GENIE_MCP_URL to use a real URL instead.

In-process requests send Host: genie.internal. main.py always allows exactly that host
in the MCP transport security check, so Genie works even when MCP_ALLOWED_HOSTS lists
only the public domain. `.internal` is reserved for private use and can't be registered,
so a DNS-rebinding page can never make a browser send it; every other host is still
checked.
"""
import re
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

INTERNAL_HOST = "genie.internal"
_CODE = re.compile(r"\b([A-Z][A-Z_]{3,}): ")


@dataclass
class ToolOutcome:
    ok: bool
    result: dict | None = None
    error_code: str | None = None
    error: str | None = None


class McpLink:
    def __init__(self, session: ClientSession):
        self.session = session

    async def declarations(self) -> list[dict]:
        """MCP tools -> Gemini function declarations (name, description, JSON schema)."""
        tools = (await self.session.list_tools()).tools
        return [{"name": t.name, "description": t.description or "",
                 "parameters": t.input_schema or {"type": "object", "properties": {}}} for t in tools]

    async def call(self, name: str, args: dict[str, Any]) -> ToolOutcome:
        res = await self.session.call_tool(name, args or {})
        if not res.is_error:
            return ToolOutcome(ok=True, result=res.structured_content or {})
        text = res.content[0].text if res.content and hasattr(res.content[0], "text") else "Tool failed"
        m = _CODE.search(text)
        code = m.group(1) if m else "TOOL_ERROR"
        message = text[m.end():] if m else text
        return ToolOutcome(ok=False, error_code=code, error=f"{code}: {message}")


@asynccontextmanager
async def open_mcp(app, token: str, url: str = ""):
    headers = {"Authorization": f"Bearer {token}"}
    if url:
        http = httpx2.AsyncClient(headers=headers, timeout=30)
        endpoint = url
    else:
        http = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app),
                                  base_url=f"http://{INTERNAL_HOST}", headers=headers, timeout=30)
        endpoint = f"http://{INTERNAL_HOST}/mcp"
    async with http:
        async with streamable_http_client(endpoint, http_client=http) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield McpLink(session)
