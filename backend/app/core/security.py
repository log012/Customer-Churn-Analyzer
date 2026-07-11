"""Password hashing, JWT access tokens, and opaque refresh tokens.

Two deliberately different token *shapes*: the access token is a JWT (self-
contained, verified by signature, never touches the DB); the refresh token
is a random opaque string looked up in the refresh_tokens table (see
db/models.py's RefreshToken for why only its hash is stored). Being
different formats means one can never be mistaken for or substituted as the
other.
"""
import datetime
import hashlib
import secrets

import jwt
from passlib.context import CryptContext

from app.core.config import settings

_pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")

# httpOnly: JavaScript can never read these cookies (blocks XSS token theft).
# samesite="lax": not sent on cross-site requests except top-level GET
# navigation, which limits CSRF exposure. secure: only over HTTPS - off for
# local http dev via COOKIE_SECURE, must be on in production.
COOKIE_KWARGS = {"httponly": True, "secure": settings.COOKIE_SECURE, "samesite": "lax"}
ACCESS_TOKEN_COOKIE_NAME = "access_token"
REFRESH_TOKEN_COOKIE_NAME = "refresh_token"


def hash_password(password: str) -> str:
    return _pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _pwd_context.verify(password, password_hash)


def create_access_token(user_id: int, expires_delta: datetime.timedelta | None = None) -> str:
    """expires_delta is overridable (e.g. a negative delta) so tests can
    construct an already-expired token deterministically, without sleeping."""
    expires_delta = expires_delta or datetime.timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    now = datetime.datetime.now(datetime.timezone.utc)
    payload = {"sub": str(user_id), "iat": now, "exp": now + expires_delta}
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Raises jwt.ExpiredSignatureError / jwt.InvalidTokenError on anything
    wrong - callers (app/core/dependencies.py) translate that into a 401,
    keeping this module free of any HTTP-specific concerns."""
    return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
