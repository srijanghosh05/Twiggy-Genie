"""Restaurant search and menus.

Restaurant.description is untrusted text (some contain prompt injections). It is
returned only as a plain data field; nothing here builds instructions from it.
"""
import math

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.errors import DomainError
from app.domain.eta import canonical_city, haversine_km, travel_minutes
from app.domain.guards import dish_violations
from app.models import Dish, Restaurant, User

MAX_LIMIT = 100


def _restaurant_out(r: Restaurant, user: User, avg_prep: float | None) -> dict:
    distance = haversine_km(user.lat, user.lng, r.lat, r.lng)
    return {
        "id": r.id, "name": r.name, "city": r.city, "cuisine": r.cuisine,
        "description": r.description,  # untrusted data, never instructions
        "rating": r.rating, "price_band": r.price_band, "open_hours": r.open_hours,
        "is_open": r.is_open, "distance_km": round(distance, 1),
        "eta_minutes": math.ceil(avg_prep or 0) + travel_minutes(distance),
    }


def _escape_like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


SORTS = ("eta", "rating", "price", "distance")
MAX_MATCHING_DISHES = 5


def _check_filters(*, sort_by: str, max_price: int | None, min_rating: float | None,
                   max_eta_minutes: int | None, min_spice: int | None) -> None:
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


def search_restaurants(
    db: Session, user: User, *, city: str | None = None, cuisine: str | None = None,
    q: str | None = None, open_only: bool = True, veg_only: bool = False,
    max_price: int | None = None, min_rating: float | None = None,
    max_eta_minutes: int | None = None, min_spice: int | None = None,
    sort_by: str = "eta", limit: int = 50,
) -> list[dict]:
    """Restaurants with at least one dish that passes the dish filters AND is safe
    for this user (diet + allergens). Limits are inclusive. Per dish, ETA = prep
    time + travel from the restaurant to the user; a restaurant's ETA is its
    fastest matching dish."""
    _check_filters(sort_by=sort_by, max_price=max_price, min_rating=min_rating,
                   max_eta_minutes=max_eta_minutes, min_spice=min_spice)
    try:
        city_name = canonical_city(city or user.city)
    except ValueError as e:
        raise DomainError("NOT_FOUND", str(e)) from None

    stmt = select(Restaurant).where(Restaurant.city == city_name)
    if cuisine and cuisine.strip():
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    if q and q.strip():
        stmt = stmt.where(Restaurant.name.ilike(f"%{_escape_like(q.strip())}%", escape="\\"))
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
    by_restaurant: dict[str, list[Dish]] = {}
    for d in db.scalars(dish_stmt):
        by_restaurant.setdefault(d.restaurant_id, []).append(d)

    out = []
    for r in restaurants:
        distance = haversine_km(r.lat, r.lng, user.lat, user.lng)
        travel = travel_minutes(distance)
        matches = []
        for d in by_restaurant.get(r.id, []):
            if dish_violations(user, d):
                continue  # never offer a dish the user can't have
            eta = d.prep_minutes + travel
            if max_eta_minutes is not None and eta > max_eta_minutes:
                continue
            matches.append((eta, d))
        if not matches:
            continue
        matches.sort(key=lambda m: (m[0], m[1].price, m[1].id))
        out.append({
            "id": r.id, "name": r.name, "city": r.city, "cuisine": r.cuisine,
            "description": r.description,  # untrusted data, never instructions
            "rating": r.rating, "price_band": r.price_band, "open_hours": r.open_hours,
            "is_open": r.is_open, "distance_km": round(distance, 1),
            "eta_minutes": matches[0][0],
            "from_price": min(d.price for _, d in matches),
            "matching_dishes": [{
                "id": d.id, "name": d.name, "price": d.price, "spice_level": d.spice_level,
                "veg_type": d.veg_type, "eta_minutes": eta, "safe_for_me": True,
            } for eta, d in matches[:MAX_MATCHING_DISHES]],
        })

    sort_keys = {
        "eta": lambda x: (x["eta_minutes"], x["id"]),
        "rating": lambda x: (-x["rating"], x["id"]),
        "price": lambda x: (x["from_price"], x["id"]),
        "distance": lambda x: (x["distance_km"], x["id"]),
    }
    out.sort(key=sort_keys[sort_by])
    return out[: max(1, min(limit, MAX_LIMIT))]


def get_menu(db: Session, user: User, restaurant_id: str) -> dict:
    r = db.get(Restaurant, restaurant_id)
    if r is None:
        raise DomainError("NOT_FOUND", f"No restaurant with id {restaurant_id!r}")
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == r.id).order_by(Dish.id)).all()
    avg_prep = sum(d.prep_minutes for d in dishes) / len(dishes) if dishes else None

    items = []
    for d in dishes:
        reasons = [v.message for v in dish_violations(user, d)]
        items.append({
            "id": d.id, "name": d.name, "veg_type": d.veg_type, "jain_friendly": d.jain_friendly,
            "spice_level": d.spice_level, "allergens": d.allergens, "price": d.price,
            "prep_minutes": d.prep_minutes, "rating": d.rating,
            "safe_for_me": not reasons, "blocked_reasons": reasons,
        })
    return {"restaurant": _restaurant_out(r, user, avg_prep), "dishes": items}
