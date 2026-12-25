"""Thin REST layer over app.domain.orders."""
import json
import time

import anyio
from fastapi import APIRouter, Depends, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import db as dbmod
from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.domain import orders
from app.models import User

router = APIRouter(prefix="/orders", tags=["orders"])


class PlaceOrderIn(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


@router.post("/preview")
def preview_order(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return orders.preview_order(db, user)


@router.post("", status_code=status.HTTP_201_CREATED)
def place_order(body: PlaceOrderIn, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)) -> dict:
    return orders.place_order(db, user, body.confirmation_id,
                              confirm_high_value=body.confirm_high_value)


@router.get("")
def list_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    return orders.list_orders(db, user)


@router.get("/{order_id}")
def get_order(order_id: str, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)) -> dict:
    return orders.get_order(db, user, order_id)


def _tracking(user_id: str, order_id: str) -> dict:
    # A fresh short-lived session per poll: a stream may stay open for minutes.
    with dbmod.SessionLocal() as db:
        return orders.order_tracking(db, db.get(User, user_id), order_id)


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def tracking_stream(first: dict, fetch, *, poll_seconds: float, heartbeat_seconds: float,
                          sleep=anyio.sleep, clock=time.monotonic, disconnected=None):
    """Yield ("status", tracking) now and on every change, ("heartbeat", {}) after
    heartbeat_seconds without any event, and stop right after DELIVERED or CANCELLED
    (nothing ever follows the final status). Time, sleeping and the data source are
    parameters, so tests drive it without real time."""
    current = first
    yield "status", current
    last_event = clock()
    while current["status"] not in orders.TERMINAL:
        await sleep(poll_seconds)
        if disconnected is not None and await disconnected():
            return
        latest = await fetch()
        if latest["status"] != current["status"]:
            current = latest
            yield "status", current
            last_event = clock()
        elif clock() - last_event >= heartbeat_seconds:
            yield "heartbeat", {}
            last_event = clock()


@router.get("/{order_id}/events")
async def order_events(order_id: str, request: Request, user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)) -> StreamingResponse:
    """Live tracking (SSE): a `status` event now and on every change, a `heartbeat`
    event after order_events_heartbeat_seconds of silence, closed after DELIVERED or CANCELLED."""
    first = await run_in_threadpool(orders.order_tracking, db, user, order_id)  # 404 before streaming
    s = get_settings()
    user_id = user.id

    async def fetch() -> dict:
        return await run_in_threadpool(_tracking, user_id, order_id)

    async def events():
        async for event, data in tracking_stream(
                first, fetch, poll_seconds=s.order_events_poll_seconds,
                heartbeat_seconds=s.order_events_heartbeat_seconds, disconnected=request.is_disconnected):
            yield _sse(event, data)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/{order_id}/cancel")
def cancel_order(order_id: str, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)) -> dict:
    return orders.cancel_order(db, user, order_id)
