"""Application settings shared across all future modules."""
import os
import secrets
from datetime import timedelta


def settings(environment: str | None = None) -> dict:
    environment = (environment or os.getenv("APP_ENV", "development")).lower()
    if environment not in ("development", "testing", "production"):
        raise ValueError(f"Unknown APP_ENV: {environment}")

    secret = os.getenv("SECRET_KEY") or None
    if environment == "production" and (not secret or len(secret) < 32):
        raise RuntimeError("Production requires a private SECRET_KEY of at least 32 characters.")

    database_url = os.getenv("DATABASE_URL") or "sqlite:///finance.db"
    if environment == "testing":
        database_url = "sqlite:///:memory:"

    return {
        "APP_ENV": environment,
        "SECRET_KEY": secret or secrets.token_hex(32),
        "DEBUG": environment == "development",
        "TESTING": environment == "testing",
        "SQLALCHEMY_DATABASE_URI": database_url,
        "SQLALCHEMY_TRACK_MODIFICATIONS": False,
        "SQLALCHEMY_ENGINE_OPTIONS": {"pool_pre_ping": True},
        "SQLITE_BUSY_TIMEOUT_MS": 5000,
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": environment == "production",
        "PERMANENT_SESSION_LIFETIME": timedelta(hours=8),
        "WTF_CSRF_TIME_LIMIT": 3600,
        "MAX_CONTENT_LENGTH": 16 * 1024 * 1024,
    }
