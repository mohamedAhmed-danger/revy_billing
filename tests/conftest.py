import pytest
from app import create_app


@pytest.fixture
def app(tmp_path):
    return create_app("testing", {
        "SQLALCHEMY_DATABASE_URI": "sqlite:///" + str(tmp_path / "test.db"),
        "SECRET_KEY": "test-secret-only",
    })


@pytest.fixture
def client(app):
    return app.test_client()
