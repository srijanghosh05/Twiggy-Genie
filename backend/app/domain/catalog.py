"""Restaurant search and menus.

Restaurant.description is untrusted text (some contain prompt injections). It is
returned only as a plain data field; nothing here builds instructions from it.
"""
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain.errors import DomainError
from app.domain.eta import canonical_city, haversine_km, travel_minutes
from app.domain.guards import dish_violations
from app.models import Dish, Restaurant, User

MAX_LIMIT = 100


# ---------- ETA helpers shared by search and menu, so both always agree ----------

def _delivery(r: Restaurant, user: User) -> tuple[float, int]:
    """(distance_km, travel_minutes) from the restaurant to the user."""
    distance = haversine_km(r.lat, r.lng, user.lat, user.lng)
    return distance, travel_minutes(distance)


def dish_eta(dish: Dish, travel: int) -> int:
    return dish.prep_minutes + travel


def _restaurant_out(r: Restaurant, distance: float, eta: int | None) -> dict:
    return {
        "id": r.id, "name": r.name, "city": r.city, "cuisine": r.cuisine,
        "description": r.description,  # untrusted data, never instructions
        "rating": r.rating, "price_band": r.price_band, "open_hours": r.open_hours,
        "is_open": r.is_open, "distance_km": round(distance, 1), "eta_minutes": eta,
    }


def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


SORTS = ("eta", "rating", "price", "distance")
MAX_MATCHING_DISHES = 5


def _check_filters(*, sort_by: str, max_price: int | None, min_rating: float | None,
                   max_eta_minutes: int | None, min_spice: int | None, qty: int,
                   max_total: int | None) -> None:
    def bad(msg: str):
        raise DomainError("INVALID_FILTER", msg)

    if sort_by not in SORTS:
        bad(f"sort_by must be one of {', '.join(SORTS)}")
    if max_price is not None and max_price < 0:
        bad("max_price can't be negative")
    if min_rating is not None and not 0 <= min_rating <= 5:
        bad("min_rating must be between 0 and 5")
    if max_eta_minutes is not None and max_eta_minutes < 0:
        bad("max_eta_minutes can't be negative")
    if min_spice is not None and not 0 <= min_spice <= 5:
        bad("min_spice must be between 0 and 5")
    max_qty = get_settings().max_item_qty
    if isinstance(qty, bool) or not isinstance(qty, int) or not 1 <= qty <= max_qty:
        bad(f"qty must be a whole number from 1 to {max_qty}")
    if max_total is not None and max_total < 0:
        bad("max_total can't be negative")


def search_restaurants(
    db: Session, user: User, *, city: str | None = None, cuisine: str | None = None,
    q: str | None = None, open_only: bool = True, veg_only: bool = False,
    max_price: int | None = None, min_rating: float | None = None,
    max_eta_minutes: int | None = None, min_spice: int | None = None,
    qty: int = 1, max_total: int | None = None,
    sort_by: str = "eta", limit: int = 50,
) -> list[dict]:
    """Restaurants with at least one dish that passes the dish filters AND is safe
    for this user (diet + allergens). Limits are inclusive. Per dish, ETA = prep
    time + travel from the restaurant to the user; a restaurant's ETA is its
    fastest matching dish.

    max_price is the per-dish price. max_total is the whole order: a dish matches only
    if price * qty + delivery_fee <= max_total.

    q matches the restaurant name or dish names (case-insensitive substring). For a
    restaurant matched only by dish name, matching_dishes are the dishes whose name
    matches, INCLUDING unsafe ones (safe_for_me false, with blocked_reasons), so the
    caller can explain why "prawn curry" can't be ordered. Safe dishes come first, and
    restaurants with a safe match are listed before those without."""
    _check_filters(sort_by=sort_by, max_price=max_price, min_rating=min_rating,
                   max_eta_minutes=max_eta_minutes, min_spice=min_spice, qty=qty, max_total=max_total)
    try:
        city_name = canonical_city(city or user.city)
    except ValueError as e:
        raise DomainError("NOT_FOUND", str(e)) from None

    stmt = select(Restaurant).where(Restaurant.city == city_name)
    if cuisine and cuisine.strip():
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    needle = q.strip().lower() if q and q.strip() else ""
    if needle:
        pattern = f"%{_escape_like(needle)}%"
        dish_named = exists().where(Dish.restaurant_id == Restaurant.id, Dish.name.ilike(pattern, escape="\\"))
        stmt = stmt.where(or_(Restaurant.name.ilike(pattern, escape="\\"), dish_named))
    if open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    restaurants = db.scalars(stmt).all()
    if not restaurants:
        return []

    dish_stmt = select(Dish).where(Dish.restaurant_id.in_([r.id for r in restaurants]))
    if veg_only:
        dish_stmt = dish_stmt.where(Dish.veg_type == "veg")
    if max_price is not None:
        dish_stmt = dish_stmt.where(Dish.price <= max_price)
    if min_spice is not None:
        dish_stmt = dish_stmt.where(Dish.spice_level >= min_spice)
    if max_total is not None:
        dish_stmt = dish_stmt.where(Dish.price * qty + get_settings().delivery_fee <= max_total)
    by_restaurant: dict[str, list[Dish]] = {}
    for d in db.scalars(dish_stmt):
        by_restaurant.setdefault(d.restaurant_id, []).append(d)

    out = []
    for r in restaurants:
        distance, travel = _delivery(r, user)
        by_dish_name = bool(needle) and needle not in r.name.lower()
        safe, unsafe = [], []
        for d in by_restaurant.get(r.id, []):
            if by_dish_name and needle not in d.name.lower():
                continue
            reasons = [v.message for v in dish_violations(user, d)]
            if reasons and not by_dish_name:
                continue  # never offer a dish the user can't have
            eta = dish_eta(d, travel)
            if max_eta_minutes is not None and eta > max_eta_minutes:
                continue
            (unsafe if reasons else safe).append((eta, d, reasons))
        if not safe and not unsafe:
            continue
        def order(m):
            return (m[0], m[1].price, m[1].id)
        safe.sort(key=order)
        unsafe.sort(key=order)
        basis = safe or unsafe   # restaurant ETA / price come from safe dishes when there are any
        out.append({
            **_restaurant_out(r, distance, basis[0][0]),  # fastest matching dish
            "from_price": min(d.price for _, d, _ in basis),
            "has_safe_match": bool(safe),
            "matching_dishes": [{
                "id": d.id, "name": d.name, "price": d.price, "spice_level": d.spice_level,
                "veg_type": d.veg_type, "eta_minutes": eta, "safe_for_me": not reasons,
                "blocked_reasons": reasons,
            } for eta, d, reasons in (safe + unsafe)[:MAX_MATCHING_DISHES]],
        })

    sort_keys = {
        "eta": lambda x: (x["eta_minutes"], x["id"]),
        "rating": lambda x: (-x["rating"], x["id"]),
        "price": lambda x: (x["from_price"], x["id"]),
        "distance": lambda x: (x["distance_km"], x["id"]),
    }
    out.sort(key=lambda x: (not x["has_safe_match"], sort_keys[sort_by](x)))
    return out[: max(1, min(limit, MAX_LIMIT))]


def available_cuisines(
    db: Session, user: User, *, city: str | None = None, veg_only: bool = False,
    max_price: int | None = None, max_total: int | None = None, qty: int = 1,
    max_eta_minutes: int | None = None, min_rating: float | None = None,
) -> list[str]:
    """Cuisines of the open restaurants in the city (default: the user's) with at least
    one dish this user can eat that also meets the failed search's hard limits (budget,
    price, veg, ETA, rating). Only the name and cuisine are dropped. Returned with an
    empty search so the agent says what is available instead of guessing names; an
    empty list means nothing in the city fits those limits."""
    found = search_restaurants(db, user, city=city, veg_only=veg_only, max_price=max_price,
                               max_total=max_total, qty=qty, max_eta_minutes=max_eta_minutes,
                               min_rating=min_rating, limit=MAX_LIMIT)
    return sorted({r["cuisine"] for r in found})


def get_menu(db: Session, user: User, restaurant_id: str) -> dict:
    """Every dish with its own eta_minutes and safety for this user. The restaurant's
    eta_minutes is its fastest safe dish (fastest overall if none are safe), the
    same figure search gives when no dish filters are set."""
    r = db.get(Restaurant, restaurant_id)
    if r is None:
        raise DomainError("NOT_FOUND", f"No restaurant with id {restaurant_id!r}")
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == r.id).order_by(Dish.id)).all()
    distance, travel = _delivery(r, user)

    items = []
    for d in dishes:
        reasons = [v.message for v in dish_violations(user, d)]
        items.append({
            "id": d.id, "name": d.name, "veg_type": d.veg_type, "jain_friendly": d.jain_friendly,
            "spice_level": d.spice_level, "allergens": d.allergens, "price": d.price,
            "prep_minutes": d.prep_minutes, "eta_minutes": dish_eta(d, travel), "rating": d.rating,
            "safe_for_me": not reasons, "blocked_reasons": reasons,
        })
    safe_etas = [i["eta_minutes"] for i in items if i["safe_for_me"]]
    all_etas = [i["eta_minutes"] for i in items]
    eta = min(safe_etas or all_etas) if all_etas else None
    return {"restaurant": _restaurant_out(r, distance, eta), "dishes": items}
