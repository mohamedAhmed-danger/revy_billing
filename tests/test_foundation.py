from sqlalchemy import text
from app.extensions import db
from app import create_app
import pytest


def test_home(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"System foundation" in response.data


def test_health(client):
    assert client.get("/api/health").get_json()["status"] == "ok"


def test_ready(client):
    assert client.get("/api/ready").get_json()["database"] == "connected"


def test_sqlite_pragmas(app):
    with app.app_context(), db.engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert connection.execute(text("PRAGMA busy_timeout")).scalar() == 5000
        assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert connection.execute(text("PRAGMA synchronous")).scalar() == 2


def test_no_business_schema(app):
    with app.app_context(), db.engine.connect() as connection:
        assert not connection.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).all()


def test_security_headers(client):
    response = client.get("/")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_not_found(client):
    assert client.get("/not-found").status_code == 404
    assert client.get("/api/not-found").get_json()["status"] == 404


def test_csrf_protected(app, client):
    @app.post("/api/test-write")
    def test_write():
        return "ok"
    assert client.post("/api/test-write").status_code == 400


def test_production_requires_secret(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "")
    with pytest.raises(RuntimeError):
        create_app("production")


def test_production_cookie_setting(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-only-production-secret-" + "x" * 32)
    app = create_app("production", {"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    assert app.config["SESSION_COOKIE_SECURE"] is True
    assert app.config["DEBUG"] is False
