"""Thin REST layer over app.domain.cart. qty bounds are checked in the domain (INVALID_QTY)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, StrictInt
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.domain import cart
from app.models import User

router = APIRouter(prefix="/cart", tags=["cart"])


class AddItemIn(BaseModel):
    dish_id: str
    qty: StrictInt = 1
    replace_cart: bool = False


class SetQtyIn(BaseModel):
    qty: StrictInt


@router.get("")
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return cart.get_cart(db, user)


@router.post("/items")
def add_item(body: AddItemIn, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)) -> dict:
    return cart.add_item(db, user, body.dish_id, body.qty, replace_cart=body.replace_cart)


@router.patch("/items/{dish_id}")
def set_qty(dish_id: str, body: SetQtyIn, user: User = Depends(get_current_user),
            db: Session = Depends(get_db)) -> dict:
    return cart.set_qty(db, user, dish_id, body.qty)


@router.delete("/items/{dish_id}")
def remove_item(dish_id: str, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)) -> dict:
    return cart.remove_item(db, user, dish_id)


@router.delete("")
def clear_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return cart.clear_cart(db, user)
