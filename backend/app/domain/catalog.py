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


def search_restaurants(
    db: Session, user: User, *, city: str | None = None, cuisine: str | None = None,
    q: str | None = None, open_only: bool = True, limit: int = 50,
) -> list[dict]:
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
    restaurants = db.scalars(stmt).all()

    ids = [r.id for r in restaurants]
    avg_prep = dict(db.execute(
        select(Dish.restaurant_id, func.avg(Dish.prep_minutes))
        .where(Dish.restaurant_id.in_(ids)).group_by(Dish.restaurant_id)
    ).all()) if ids else {}

    out = [_restaurant_out(r, user, avg_prep.get(r.id)) for r in restaurants]
    out.sort(key=lambda x: (x["distance_km"], x["id"]))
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
