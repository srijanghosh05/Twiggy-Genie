"""One cart per user, dishes from one restaurant. Every query filters on user.id."""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.domain.errors import DomainError
from app.domain.eta import haversine_km, travel_minutes
from app.domain.guards import enforce_dish_rules, ensure_open
from app.models import Cart, CartItem, Dish, User


def load_cart(db: Session, user: User) -> Cart | None:
    return db.scalar(
        select(Cart).where(Cart.user_id == user.id)
        .options(selectinload(Cart.items).selectinload(CartItem.dish).selectinload(Dish.restaurant))
    )


def _get_or_create_cart(db: Session, user: User) -> Cart:
    cart = load_cart(db, user)
    if cart is None:
        cart = Cart(user_id=user.id, items=[])
        db.add(cart)
    return cart


def price_cart(user: User, cart: Cart | None) -> dict:
    """Lines, subtotal, delivery fee, total and ETA. Shared by GET /cart and preview."""
    items = cart.items if cart else []
    lines = [{
        "dish_id": i.dish.id, "name": i.dish.name, "unit_price": i.dish.price,
        "qty": i.qty, "line_total": i.dish.price * i.qty,
    } for i in items]
    if not lines:
        return {"restaurant": None, "items": [], "subtotal": 0, "delivery_fee": 0,
                "total": 0, "eta_minutes": None}

    r = items[0].dish.restaurant
    subtotal = sum(line["line_total"] for line in lines)
    fee = get_settings().delivery_fee
    distance = haversine_km(r.lat, r.lng, user.lat, user.lng)
    return {
        "restaurant": {"id": r.id, "name": r.name, "is_open": r.is_open},
        "items": lines, "subtotal": subtotal, "delivery_fee": fee, "total": subtotal + fee,
        "eta_minutes": max(i.dish.prep_minutes for i in items) + travel_minutes(distance),
    }


def _check_qty(qty: int, *, allow_zero: bool = False) -> None:
    max_qty = get_settings().max_item_qty
    low = 0 if allow_zero else 1
    if isinstance(qty, bool) or not isinstance(qty, int) or not low <= qty <= max_qty:
        raise DomainError("INVALID_QTY", f"qty must be a whole number from {low} to {max_qty}")


def _find_item(cart: Cart | None, dish_id: str) -> CartItem | None:
    return next((i for i in cart.items if i.dish_id == dish_id), None) if cart else None


def get_cart(db: Session, user: User) -> dict:
    return price_cart(user, load_cart(db, user))


def add_item(db: Session, user: User, dish_id: str, qty: int, *, replace_cart: bool = False) -> dict:
    try:
        return _add_item_once(db, user, dish_id, qty, replace_cart=replace_cart)
    except IntegrityError:
        # A concurrent first-time add created this user's cart (unique Cart.user_id), or
        # added the same dish (unique cart_id+dish_id), between our read and commit.
        # Roll back and retry once: the retry reloads that cart and re-runs every check.
        db.rollback()
        return _add_item_once(db, user, dish_id, qty, replace_cart=replace_cart)


def _add_item_once(db: Session, user: User, dish_id: str, qty: int, *, replace_cart: bool) -> dict:
    _check_qty(qty)
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise DomainError("NOT_FOUND", f"No dish with id {dish_id!r}")
    ensure_open(dish.restaurant)
    enforce_dish_rules(user, dish)

    cart = _get_or_create_cart(db, user)
    other_restaurant = bool(cart.items) and cart.restaurant_id != dish.restaurant_id
    if other_restaurant and not replace_cart:
        raise DomainError(
            "CART_CONFLICT",
            f"Your cart has dishes from {cart.restaurant_id}; {dish.id} is from {dish.restaurant_id}. "
            "Pass replace_cart=true to empty the cart and start a new one.",
        )
    existing = None if other_restaurant else _find_item(cart, dish.id)
    if existing and existing.qty + qty > get_settings().max_item_qty:
        raise DomainError("INVALID_QTY", f"That would make {existing.qty + qty} of {dish.id}; "
                          f"the most is {get_settings().max_item_qty}")

    # All checks passed; now change the cart.
    if other_restaurant:
        cart.items.clear()
        db.flush()
    cart.restaurant_id = dish.restaurant_id
    if existing:
        existing.qty += qty
    else:
        cart.items.append(CartItem(dish=dish, qty=qty))
    db.commit()
    return get_cart(db, user)


def set_qty(db: Session, user: User, dish_id: str, qty: int) -> dict:
    _check_qty(qty, allow_zero=True)
    cart = load_cart(db, user)
    item = _find_item(cart, dish_id)
    if item is None:
        raise DomainError("NOT_FOUND", f"{dish_id!r} is not in your cart")
    if qty == 0:
        return remove_item(db, user, dish_id)
    # Re-check: the profile or restaurant may have changed since the dish was added.
    ensure_open(item.dish.restaurant)
    enforce_dish_rules(user, item.dish)
    item.qty = qty
    db.commit()
    return get_cart(db, user)


def remove_item(db: Session, user: User, dish_id: str) -> dict:
    cart = load_cart(db, user)
    item = _find_item(cart, dish_id)
    if item is None:
        raise DomainError("NOT_FOUND", f"{dish_id!r} is not in your cart")
    cart.items.remove(item)
    if not cart.items:
        cart.restaurant_id = None
    db.commit()
    return get_cart(db, user)


def clear_cart(db: Session, user: User) -> dict:
    cart = load_cart(db, user)
    if cart is not None:
        cart.items.clear()
        cart.restaurant_id = None
        db.commit()
    return get_cart(db, user)
