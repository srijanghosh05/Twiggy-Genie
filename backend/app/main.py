"""FastAPI app: REST API, POST /api/eval/token, and the MCP server at /mcp.

    uvicorn app.main:app --reload
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from mcp.server.transport_security import TransportSecuritySettings

from app.config import check_secrets, get_settings
from app.db import init_db
from app.domain.errors import DomainError
from app.agent.mcp_link import INTERNAL_HOST
from app.mcp_server.server import build_mcp_server
from app.routers import auth, cart, eval, genie, orders, restaurants

LOCAL_ORIGINS = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]


def _split(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def create_app() -> FastAPI:
    settings = get_settings()
    origins = _split(settings.cors_origins)

    mcp = build_mcp_server()  # fresh per app: its session manager can only run once
    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            # Genie's in-process MCP calls use Host: genie.internal (see app/agent/mcp_link.py);
            # allow exactly that, so the check stays on for every outside host.
            allowed_hosts=_split(settings.mcp_allowed_hosts) + [INTERNAL_HOST],
            allowed_origins=LOCAL_ORIGINS + origins,
        ),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        check_secrets(get_settings())  # refuse to start with a weak JWT secret
        init_db()
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,  # auth is a bearer header, not cookies
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, exc: DomainError) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.http_status == 401 else None
        return JSONResponse(status_code=exc.http_status, content=exc.to_dict(), headers=headers)

    for module in (auth, eval, genie, restaurants, cart, orders):
        app.include_router(module.router)

    # Last, so FastAPI routes match first. The sub-app serves exactly /mcp.
    app.mount("/", mcp_app)
    app.state.mcp = mcp
    return app


app = create_app()
