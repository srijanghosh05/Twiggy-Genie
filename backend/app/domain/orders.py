"""Two-step ordering: preview_order issues a Confirmation, place_order redeems it.

place_order runs every check before it claims the confirmation, so any refusal
(including HIGH_VALUE_CONFIRMATION_REQUIRED) leaves the confirmation usable.

Order status is computed, not stored: PLACED -> ACCEPTED -> PREPARING ->
OUT_FOR_DELIVERY -> DELIVERED, one stage per settings.sim_seconds_per_stage since
placed_at. cancelled_at set means CANCELLED. Functions that depend on the clock take an
optional `now` so tests can set the time instead of sleeping.
"""
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.domain.cart import load_cart, price_cart
from app.domain.errors import DomainError
from app.domain.guards import enforce_dish_rules, ensure_open
from app.models import Cart, Confirmation, Order, User, utcnow

# Same message whether the id is made up or belongs to someone else, so ids can't be probed.
_INVALID_CONFIRMATION = "Unknown confirmation id. Call preview_order to get a new one."


def as_utc(dt: datetime) -> datetime:
    """SQLite hands back naive datetimes; Postgres gives aware ones. Treat naive as UTC."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def cart_hash(restaurant_id: str | None, lines: list[dict]) -> str:
    key = sorted((line["dish_id"], line["qty"], line["unit_price"]) for line in lines)
    return hashlib.sha256(json.dumps([restaurant_id, key]).encode()).hexdigest()


def delivery_address(user: User) -> str:
    return user.address or f"{user.city} (city centre)"


def check_cart_lines(user: User, cart: Cart) -> None:
    """Re-run the hard rules on every item: profile or restaurant may have changed."""
    for item in cart.items:
        ensure_open(item.dish.restaurant)
        enforce_dish_rules(user, item.dish)


def preview_order(db: Session, user: User) -> dict:
    cart = load_cart(db, user)
    if cart is None or not cart.items:
        raise DomainError("CART_EMPTY", "Your cart is empty")
    check_cart_lines(user, cart)

    s = get_settings()
    priced = price_cart(user, cart)
    now = utcnow()
    conf = Confirmation(
        id=secrets.token_urlsafe(32), user_id=user.id,
        cart_hash=cart_hash(priced["restaurant"]["id"], priced["items"]),
        total=priced["total"], high_value=priced["total"] > s.high_value_threshold,
        created_at=now, expires_at=now + timedelta(seconds=s.confirmation_ttl_seconds),
    )
    db.add(conf)
    db.commit()

    out = {
        "confirmation_id": conf.id, **priced, "address": delivery_address(user),
        "expires_at": conf.expires_at.isoformat(), "high_value": conf.high_value,
        # Budget is advisory: reported so the assistant can ask, never enforced here.
        "budget": user.default_budget, "over_budget": conf.total > user.default_budget,
    }
    if conf.high_value:
        out["message"] = (f"Total ₹{conf.total} is over ₹{s.high_value_threshold}. Ask the user to "
                          "confirm again explicitly, then place the order with confirm_high_value=true.")
    return out


def place_order(db: Session, user: User, confirmation_id: str, *, confirm_high_value: bool = False) -> dict:
    conf = db.scalar(select(Confirmation).where(
        Confirmation.id == confirmation_id, Confirmation.user_id == user.id))
    if conf is None:
        raise DomainError("CONFIRMATION_INVALID", _INVALID_CONFIRMATION)
    if conf.used_at is not None:
        raise DomainError("CONFIRMATION_USED", "This confirmation was already used")
    if as_utc(conf.expires_at) <= utcnow():
        raise DomainError("CONFIRMATION_EXPIRED", "This confirmation has expired. Preview the order again.")

    cart = load_cart(db, user)
    priced = price_cart(user, cart)
    if not priced["items"] or cart_hash(priced["restaurant"]["id"], priced["items"]) != conf.cart_hash:
        raise DomainError("CART_CHANGED", "Your cart changed after the preview. Preview the order again.")
    if conf.high_value and not confirm_high_value:
        raise DomainError(
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            f"Total ₹{conf.total} is over ₹{get_settings().high_value_threshold}. Ask the user to confirm "
            "again, then retry with confirm_high_value=true. This confirmation is still valid.",
        )
    check_cart_lines(user, cart)

    # Every check passed. Claim the confirmation atomically: of two concurrent
    # requests only one UPDATE matches used_at IS NULL.
    claimed = db.execute(
        update(Confirmation)
        .where(Confirmation.id == conf.id, Confirmation.user_id == user.id, Confirmation.used_at.is_(None))
        .values(used_at=utcnow())
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        db.rollback()
        raise DomainError("CONFIRMATION_USED", "This confirmation was already used")

    order = Order(
        user_id=user.id, restaurant_id=priced["restaurant"]["id"], confirmation_id=conf.id,
        items=priced["items"],  # snapshot of names and prices at order time
        subtotal=priced["subtotal"], delivery_fee=priced["delivery_fee"], total=priced["total"],
        address=delivery_address(user), eta_minutes=priced["eta_minutes"],
    )
    db.add(order)
    cart.items.clear()
    cart.restaurant_id = None
    try:
        db.commit()
    except IntegrityError:  # backstop: unique Order.confirmation_id
        db.rollback()
        raise DomainError("CONFIRMATION_USED", "This confirmation was already used") from None
    return order_out(order)


STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
CANCELLED = "CANCELLED"
CANCELLABLE = ("PLACED", "ACCEPTED", "PREPARING")


def order_status(o: Order, now: datetime | None = None) -> tuple[str, list[dict]]:
    """Return (status, timeline). The timeline lists each stage reached and when."""
    placed = as_utc(o.placed_at)
    step = timedelta(seconds=max(1, get_settings().sim_seconds_per_stage))
    cancelled = as_utc(o.cancelled_at) if o.cancelled_at else None
    until = cancelled or as_utc(now or utcnow())

    reached = min(max(0, int((until - placed) / step)), len(STAGES) - 1)
    timeline = [{"stage": STAGES[i], "at": (placed + i * step).isoformat()} for i in range(reached + 1)]
    if cancelled:
        timeline.append({"stage": CANCELLED, "at": cancelled.isoformat()})
        return CANCELLED, timeline
    return STAGES[reached], timeline


def order_out(o: Order, now: datetime | None = None) -> dict:
    status, timeline = order_status(o, now)
    return {
        "id": o.id, "restaurant_id": o.restaurant_id,
        "restaurant_name": o.restaurant.name if o.restaurant else "", "items": o.items,
        "subtotal": o.subtotal, "delivery_fee": o.delivery_fee, "total": o.total,
        "address": o.address, "eta_minutes": o.eta_minutes,
        "placed_at": as_utc(o.placed_at).isoformat(),
        "estimated_delivery_at": (as_utc(o.placed_at) + timedelta(minutes=o.eta_minutes)).isoformat(),
        "status": status, "timeline": timeline,
    }


def _own_order(db: Session, user: User, order_id: str) -> Order:
    o = db.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id))
    if o is None:
        raise DomainError("NOT_FOUND", f"No order with id {order_id!r}")
    return o


def list_orders(db: Session, user: User, *, now: datetime | None = None) -> list[dict]:
    orders = db.scalars(
        select(Order).where(Order.user_id == user.id).options(selectinload(Order.restaurant))
        .order_by(Order.placed_at.desc(), Order.id.desc())
    ).all()
    return [order_out(o, now) for o in orders]


TERMINAL = ("DELIVERED", CANCELLED)


def order_tracking(db: Session, user: User, order_id: str, *, now: datetime | None = None) -> dict:
    """What GET /orders/{id}/events pushes: {status, timeline, eta_minutes}."""
    o = order_out(_own_order(db, user, order_id), now)
    return {"status": o["status"], "timeline": o["timeline"], "eta_minutes": o["eta_minutes"]}


def get_order(db: Session, user: User, order_id: str, *, now: datetime | None = None) -> dict:
    return order_out(_own_order(db, user, order_id), now)


def cancel_order(db: Session, user: User, order_id: str, *, now: datetime | None = None) -> dict:
    """Cancel while PLACED, ACCEPTED or PREPARING; CANNOT_CANCEL otherwise."""
    now = as_utc(now or utcnow())
    o = _own_order(db, user, order_id)  # another user's order -> NOT_FOUND
    status, _ = order_status(o, now)
    if status == CANCELLED:
        raise DomainError("CANNOT_CANCEL", "This order is already cancelled")
    if status not in CANCELLABLE:
        raise DomainError("CANNOT_CANCEL", f"The order is {status.replace('_', ' ').lower()} and can't be cancelled")

    # Conditional write, so two concurrent cancels can't both succeed.
    done = db.execute(
        update(Order)
        .where(Order.id == o.id, Order.user_id == user.id, Order.cancelled_at.is_(None))
        .values(cancelled_at=now)
        .execution_options(synchronize_session=False)
    ).rowcount
    if done != 1:
        db.rollback()
        raise DomainError("CANNOT_CANCEL", "This order is already cancelled")
    db.commit()
    db.refresh(o)
    return order_out(o, now)
