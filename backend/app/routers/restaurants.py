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
    open_only: bool = True, limit: int = 50,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> list[dict]:
    return catalog.search_restaurants(db, user, city=city, cuisine=cuisine, q=q,
                                      open_only=open_only, limit=limit)


@router.get("/{restaurant_id}/menu")
def get_menu(restaurant_id: str, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)) -> dict:
    return catalog.get_menu(db, user, restaurant_id)
