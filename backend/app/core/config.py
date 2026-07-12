"""All security-relevant settings come from the environment (backend/.env),
never hardcoded - the one exception is a clearly-marked dev-only JWT secret
fallback so local development works out of the box, the same way
docker-compose.yml's Postgres password is a dev-only default.
"""
import logging
import os

logger = logging.getLogger("churn_analyzer")

_DEV_ONLY_JWT_SECRET = "dev-only-insecure-secret-change-me"


class Settings:
    JWT_SECRET_KEY: str = os.environ.get("JWT_SECRET_KEY", _DEV_ONLY_JWT_SECRET)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
    REFRESH_TOKEN_EXPIRE_DAYS: int = int(os.environ.get("REFRESH_TOKEN_EXPIRE_DAYS", "14"))
    # False for local http dev; MUST be true (via env) once served over https.
    COOKIE_SECURE: bool = os.environ.get("COOKIE_SECURE", "false").lower() == "true"
    # The Vite dev server's default origin - a real allowlist (and no
    # wildcard, since allow_credentials=True forbids "*" anyway) is a
    # Phase 9 hardening concern once there's a real deployed frontend URL.
    CORS_ORIGINS: list[str] = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")


settings = Settings()

if settings.JWT_SECRET_KEY == _DEV_ONLY_JWT_SECRET:
    logger.warning(
        "Using the insecure default JWT_SECRET_KEY - fine for local dev, "
        "never for anything real. Set JWT_SECRET_KEY in backend/.env."
    )
