"""Email/password signup and login. Both return a bearer JWT.

This module only validates input; account logic lives in app.domain.auth."""
import re

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.domain import auth
from app.domain.auth import BCRYPT_MAX_BYTES
from app.domain.eta import canonical_city
from app.domain.rules import ALLERGENS, DIETS, normalize_allergen, normalize_diet
from app.models import User

router = APIRouter(prefix="/auth", tags=["auth"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _clean_email(v: str) -> str:
    v = v.strip().lower()
    if not _EMAIL_RE.match(v) or len(v) > 255:
        raise ValueError("invalid email address")
    return v


def _check_city(v: str) -> str:
    return canonical_city(v)  # raises ValueError for unsupported cities


def _check_diet(v: str) -> str:
    v = normalize_diet(v)  # "non-veg" / "Non Veg" -> "nonveg"
    if v not in DIETS:
        raise ValueError(f"diet must be one of {', '.join(DIETS)}")
    return v


def _check_allergens(v: list[str]) -> list[str]:
    # Reject unknown names: storing one the guardrail can't match would fail open.
    out = sorted({normalize_allergen(a) for a in v})
    unknown = [a for a in out if a not in ALLERGENS]
    if unknown:
        raise ValueError(f"unknown allergen(s) {unknown}; known: {', '.join(ALLERGENS)}")
    return out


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

    _city = field_validator("city")(_check_city)
    _diet = field_validator("diet")(_check_diet)
    _allergens = field_validator("allergens")(_check_allergens)

    @model_validator(mode="after")
    def _coords(self) -> "SignupIn":
        if (self.lat is None) != (self.lng is None):
            raise ValueError("give both lat and lng, or neither")
        return self


class ProfileUpdateIn(BaseModel):
    """PATCH /auth/me: every field optional, same rules as signup. Email and password
    can't be changed here. Defaults are never validated, so only sent fields are."""
    model_config = {"extra": "forbid"}

    name: str = Field(default=None, min_length=1, max_length=120)
    address: str = Field(default=None, max_length=255)
    city: str = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    diet: str = None
    allergens: list[str] = None
    default_budget: int = Field(default=None, gt=0)

    _city = field_validator("city")(_check_city)
    _diet = field_validator("diet")(_check_diet)
    _allergens = field_validator("allergens")(_check_allergens)

    @model_validator(mode="after")
    def _coords(self) -> "ProfileUpdateIn":
        sent = self.model_fields_set
        if ("lat" in sent) != ("lng" in sent) or (self.lat is None) != (self.lng is None):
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


def _token_out(user: User) -> TokenOut:
    return TokenOut(access_token=auth.issue_token(user), user=UserOut.model_validate(user))


@router.post("/signup", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def signup(body: SignupIn, db: Session = Depends(get_db)) -> TokenOut:
    return _token_out(auth.signup(db, **body.model_dump()))


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)) -> TokenOut:
    return _token_out(auth.authenticate(db, body.email, body.password))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.patch("/me", response_model=UserOut)
def update_me(body: ProfileUpdateIn, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)) -> User:
    return auth.update_profile(db, user, **body.model_dump(exclude_unset=True))
