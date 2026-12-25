"""FastAPI app: REST API, POST /api/eval/token, and the MCP server at /mcp.

    uvicorn app.main:app --reload
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy.exc import SQLAlchemyError

from app.config import check_secrets, get_settings
from app import db as dbmod
from app.domain.errors import DomainError
from app.agent.mcp_link import INTERNAL_HOST
from app.mcp_server.server import build_mcp_server
from app.routers import auth, cart, eval, genie, orders, restaurants

LOCAL_ORIGINS = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]
DB_RETRY_AFTER_SECONDS = "5"
DB_UNAVAILABLE = {"error": {"code": "DB_UNAVAILABLE",
                            "message": "The database is waking up or unreachable. Retry in a few seconds."}}
INTERNAL = {"error": {"code": "INTERNAL", "message": "Something went wrong"}}
log = logging.getLogger(__name__)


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
        try:
            dbmod.init_db()  # connects through the retry, so a sleeping Neon is fine
        except SQLAlchemyError as e:
            if not dbmod.is_db_unavailable(e):
                raise
            # Start anyway: requests get 503 DB_UNAVAILABLE and /health/db reports 503
            # until the database answers (production tables already exist).
            log.error("Database unreachable at startup (%s); starting anyway, tables not checked",
                      type(e).__name__)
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
        """Process is up. No database access, so it stays cheap."""
        return {"status": "ok"}

    @app.get("/health/db", tags=["meta"])
    def health_db():
        """SELECT 1 through the connect retry; for an uptime pinger (also keeps Neon awake)."""
        try:
            dbmod.ping()
        except SQLAlchemyError as e:
            log.warning("GET /health/db: database unavailable (%s)", type(e).__name__)
            return JSONResponse(status_code=503, content={"status": "error", "db": "unavailable"},
                                headers={"Retry-After": DB_RETRY_AFTER_SECONDS})
        return {"status": "ok", "db": "ok"}

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, exc: DomainError) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.http_status == 401 else None
        return JSONResponse(status_code=exc.http_status, content=exc.to_dict(), headers=headers)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        if dbmod.is_db_unavailable(exc):
            log.warning("%s %s: database unavailable (%s)", request.method, request.url.path, type(exc).__name__)
            return JSONResponse(status_code=503, content=DB_UNAVAILABLE,
                                headers={"Retry-After": DB_RETRY_AFTER_SECONDS})
        return internal_error_response(request, exc)

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        # Starlette re-raises after sending this, so the server also logs it its own way.
        return internal_error_response(request, exc)

    for module in (auth, eval, genie, restaurants, cart, orders):
        app.include_router(module.router)

    # Last, so FastAPI routes match first. The sub-app serves exactly /mcp.
    app.mount("/", mcp_app)
    app.state.mcp = mcp
    return app


def internal_error_response(request: Request, exc: BaseException) -> JSONResponse:
    """500 with a fixed body; the traceback goes to the server log only."""
    log.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(status_code=500, content=INTERNAL)


app = create_app()
