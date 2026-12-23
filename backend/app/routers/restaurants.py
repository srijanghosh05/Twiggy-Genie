"""Thin REST layer over app.domain.catalog."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.domain import catalog
from app.models import User

router = APIRouter(prefix="/restaurants", tags=["catalog"])


@router.get("")
def list_restaurants(
    city: str | None = None, cuisine: str | None = None, q: str | None = None,
    open_only: bool = True, veg_only: bool = False, max_price: int | None = None,
    min_rating: float | None = None, max_eta_minutes: int | None = None,
    min_spice: int | None = None, qty: int = 1, max_total: int | None = None,
    sort_by: str = "eta", limit: int = 50,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> list[dict]:
    # Filter values are validated in the domain (INVALID_FILTER), same as for MCP.
    return catalog.search_restaurants(
        db, user, city=city, cuisine=cuisine, q=q, open_only=open_only, veg_only=veg_only,
        max_price=max_price, min_rating=min_rating, max_eta_minutes=max_eta_minutes,
        min_spice=min_spice, qty=qty, max_total=max_total, sort_by=sort_by, limit=limit,
    )


@router.get("/{restaurant_id}/menu")
def get_menu(restaurant_id: str, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)) -> dict:
    return catalog.get_menu(db, user, restaurant_id)
