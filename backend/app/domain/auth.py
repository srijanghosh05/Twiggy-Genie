"""Password hashing and JWT helpers. Pure functions, no FastAPI or DB."""
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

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
