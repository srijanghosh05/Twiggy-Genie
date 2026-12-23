"""Thin REST layer over app.domain.orders."""
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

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


@router.post("/{order_id}/cancel")
def cancel_order(order_id: str, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)) -> dict:
    return orders.cancel_order(db, user, order_id)
