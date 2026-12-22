"""Email/password signup and login. Both return a bearer JWT."""
import re

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.domain.auth import (
    BCRYPT_MAX_BYTES,
    DUMMY_HASH,
    create_token,
    hash_password,
    verify_password,
)
from app.domain.eta import canonical_city, city_centre
from app.domain.rules import ALLERGENS, DIETS, normalize_allergen
from app.models import User

router = APIRouter(prefix="/auth", tags=["auth"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _clean_email(v: str) -> str:
    v = v.strip().lower()
    if not _EMAIL_RE.match(v) or len(v) > 255:
        raise ValueError("invalid email address")
    return v


class SignupIn(BaseModel):
    email: str
    password: str = Field(min_length=8)
    name: str = Field(default="Twiggy user", min_length=1, max_length=120)
    city: str
    diet: str
    allergens: list[str] = Field(default_factory=list)
    address: str = Field(default="", max_length=255)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    default_budget: int = Field(default=500, gt=0)

    _email = field_validator("email")(_clean_email)

    @field_validator("password")
    @classmethod
    def _password_fits_bcrypt(cls, v: str) -> str:
        if len(v.encode("utf-8")) > BCRYPT_MAX_BYTES:
            raise ValueError(f"password must be at most {BCRYPT_MAX_BYTES} bytes")
        return v

    @field_validator("city")
    @classmethod
    def _city(cls, v: str) -> str:
        return canonical_city(v)  # raises ValueError for unsupported cities

    @field_validator("diet")
    @classmethod
    def _diet(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in DIETS:
            raise ValueError(f"diet must be one of {', '.join(DIETS)}")
        return v

    @field_validator("allergens")
    @classmethod
    def _allergens(cls, v: list[str]) -> list[str]:
        # Reject unknown names: storing one the guardrail can't match would fail open.
        out = sorted({normalize_allergen(a) for a in v})
        unknown = [a for a in out if a not in ALLERGENS]
        if unknown:
            raise ValueError(f"unknown allergen(s) {unknown}; known: {', '.join(ALLERGENS)}")
        return out

    @model_validator(mode="after")
    def _coords(self) -> "SignupIn":
        if (self.lat is None) != (self.lng is None):
            raise ValueError("give both lat and lng, or neither")
        return self


class LoginIn(BaseModel):
    email: str
    password: str

    _email = field_validator("email")(_clean_email)


class UserOut(BaseModel):
    id: str
    email: str | None
    name: str
    city: str
    address: str
    diet: str
    allergens: list[str]
    default_budget: int

    model_config = {"from_attributes": True}


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


def _token_for(user: User) -> TokenOut:
    s = get_settings()
    token = create_token(user.id, secret=s.jwt_secret, ttl_hours=s.jwt_ttl_hours)
    return TokenOut(access_token=token, user=UserOut.model_validate(user))


@router.post("/signup", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def signup(body: SignupIn, db: Session = Depends(get_db)) -> TokenOut:
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    lat, lng = (body.lat, body.lng) if body.lat is not None else city_centre(body.city)
    user = User(
        email=body.email, password_hash=hash_password(body.password), name=body.name,
        city=body.city, address=body.address, lat=lat, lng=lng, diet=body.diet,
        allergens=body.allergens, default_budget=body.default_budget,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # lost a race with a concurrent signup for the same email
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists") from None
    return _token_for(user)


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)) -> TokenOut:
    user = db.scalar(select(User).where(User.email == body.email))
    stored = user.password_hash if user and user.password_hash else DUMMY_HASH
    ok = verify_password(body.password, stored)
    if not (user and user.password_hash and ok):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _token_for(user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user
