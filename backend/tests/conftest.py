"""Test set-up: a real PostgreSQL database (fika_test), emptied before each test."""

import pytest

from app import create_app
from app.extensions import db, limiter
from app.mail import outbox


@pytest.fixture(scope="session")
def app():
    app = create_app("testing")
    with app.app_context():
        db.drop_all()
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture(autouse=True)
def clean_database(app):
    yield
    db.session.rollback()
    tables = ", ".join(table.name for table in db.metadata.sorted_tables)
    db.session.execute(db.text(f"TRUNCATE {tables} CASCADE"))
    db.session.commit()
    outbox.clear()
    limiter.reset()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def accounts(app):
    """The sample accounts, as in development (password Fika2026!)."""
    from app.cli import seed_sample_accounts

    seed_sample_accounts()


WEB = {"X-Fika-Client": "web"}


def log_in(client, email="parent@example.com", password="Fika2026!"):
    """Logs in; returns the access token. The refresh cookie stays in `client`."""
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.get_json()
    return response.get_json()["accessToken"]


def bearer(token):
    return {"Authorization": f"Bearer {token}"}
