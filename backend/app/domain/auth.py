"""Accounts: password hashing, JWTs, signup and login.

Hashing and token helpers are pure. signup/authenticate take a Session and raise
DomainError, like the rest of app/domain, so routers stay thin.
"""
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain.errors import DomainError
from app.domain.eta import city_centre
from app.models import User

ALGORITHM = "HS256"
BCRYPT_MAX_BYTES = 72  # bcrypt ignores (bcrypt>=5: rejects) anything past 72 bytes


class InvalidToken(Exception):
    pass


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:  # malformed hash or over-long password
        return False


# Used on login when the email is unknown, so the response time doesn't reveal
# whether an account exists.
DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password")


def create_token(user_id: str, *, secret: str, ttl_hours: int, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    payload = {"sub": user_id, "iat": now, "exp": now + timedelta(hours=ttl_hours)}
    return jwt.encode(payload, secret, algorithm=ALGORITHM)


def decode_token(token: str, *, secret: str) -> str:
    """Return the user id in a valid token, or raise InvalidToken."""
    try:
        payload = jwt.decode(token, secret, algorithms=[ALGORITHM], options={"require": ["sub", "exp"]})
    except jwt.PyJWTError as e:
        raise InvalidToken(str(e)) from e
    sub = payload["sub"]
    if not isinstance(sub, str) or not sub:
        raise InvalidToken("bad subject")
    return sub


# ---------- accounts (DB) ----------

_EMAIL_TAKEN = "An account with this email already exists"
_BAD_LOGIN = "Incorrect email or password"


def issue_token(user: User) -> str:
    s = get_settings()
    return create_token(user.id, secret=s.jwt_secret, ttl_hours=s.jwt_ttl_hours)


def signup(
    db: Session, *, email: str, password: str, name: str, city: str, diet: str,
    allergens: list[str], address: str = "", lat: float | None = None,
    lng: float | None = None, default_budget: int = 500,
) -> User:
    """Create a user from already-validated input (email lowercased, city canonical,
    diet and allergens normalised). Missing coordinates default to the city centre."""
    if db.scalar(select(User.id).where(User.email == email)):
        raise DomainError("EMAIL_TAKEN", _EMAIL_TAKEN)
    if lat is None or lng is None:
        lat, lng = city_centre(city)
    user = User(
        email=email, password_hash=hash_password(password), name=name, city=city,
        address=address, lat=lat, lng=lng, diet=diet, allergens=allergens,
        default_budget=default_budget,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # lost a race with a concurrent signup for the same email
        db.rollback()
        raise DomainError("EMAIL_TAKEN", _EMAIL_TAKEN) from None
    return user


PROFILE_FIELDS = ("name", "address", "city", "lat", "lng", "diet", "allergens", "default_budget")


def update_profile(db: Session, user: User, **fields) -> User:
    """Apply already-validated profile changes. A new city without coordinates moves the
    user to that city's centre, so ETAs never use the old city's location."""
    unknown = set(fields) - set(PROFILE_FIELDS)
    if unknown:
        raise ValueError(f"not profile fields: {sorted(unknown)}")
    if "city" in fields and fields.get("lat") is None:
        fields["lat"], fields["lng"] = city_centre(fields["city"])
    elif "lat" in fields and fields["lat"] is None:  # explicit null: back to the city centre
        fields["lat"], fields["lng"] = city_centre(fields.get("city", user.city))
    for name, value in fields.items():
        setattr(user, name, value)
    db.commit()
    db.refresh(user)
    return user


def create_eval_user(db: Session, *, diet: str, allergens: list[str], city: str, budget: int) -> User:
    """Fresh password-less user for the organiser's automated tests (POST /api/eval/token).
    Input must already be validated: diet and allergens normalised, city canonical."""
    lat, lng = city_centre(city)
    user = User(
        email=None, password_hash=None, name="Eval user", city=city, lat=lat, lng=lng,
        diet=diet, allergens=allergens, default_budget=budget, is_eval=True,
    )
    db.add(user)
    db.commit()
    return user


def profile_out(user: User) -> dict:
    return {
        "id": user.id, "name": user.name, "city": user.city, "address": user.address,
        "diet": user.diet, "allergens": user.allergens or [], "budget": user.default_budget,
        "is_eval": user.is_eval,
    }


def authenticate(db: Session, email: str, password: str) -> User:
    """Return the user, or raise INVALID_CREDENTIALS. Unknown email, wrong password and
    password-less (eval/token) users all get the same error, after the same bcrypt work."""
    user = db.scalar(select(User).where(User.email == email))
    stored = user.password_hash if user and user.password_hash else DUMMY_HASH
    ok = verify_password(password, stored)
    if not (user and user.password_hash and ok):
        raise DomainError("INVALID_CREDENTIALS", _BAD_LOGIN)
    return user
