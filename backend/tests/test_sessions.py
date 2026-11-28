"""Staying signed in, refreshing, and logging out (api/decisions/0001)."""

from datetime import timedelta

import pytest
from flask_jwt_extended import create_access_token

from app import clock
from app.models import User
from conftest import WEB, bearer, log_in
from contract import assert_matches_contract

REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"


def cookie(client):
    found = client.get_cookie("fika_refresh", path="/api/v1/auth")
    return found.value if found else None


def test_reopening_the_app_signs_back_in_from_the_cookie(client, accounts):
    log_in(client, "admin@example.com")
    response = client.post(REFRESH, headers=WEB)
    assert response.status_code == 200
    assert_matches_contract(response, "/auth/refresh", "post")
    body = response.get_json()
    assert body["user"]["email"] == "admin@example.com"
    me = client.get("/api/v1/me", headers=bearer(body["accessToken"]))
    assert me.status_code == 200


def test_without_a_cookie_there_is_no_session(client):
    response = client.post(REFRESH, headers=WEB)
    assert response.status_code == 401
    assert_matches_contract(response, "/auth/refresh", "post")


def test_each_refresh_gives_a_new_cookie(client, accounts):
    log_in(client)
    first = cookie(client)
    client.post(REFRESH, headers=WEB)
    second = cookie(client)
    assert first and second and first != second


def test_two_tabs_opening_at_once_both_get_in(client, accounts):
    log_in(client)
    old = cookie(client)
    assert client.post(REFRESH, headers=WEB).status_code == 200
    # The second tab still sends the old cookie, a moment later.
    client.set_cookie("fika_refresh", old, path="/api/v1/auth")
    assert client.post(REFRESH, headers=WEB).status_code == 200


def test_an_old_cookie_used_later_ends_the_session_everywhere(client, accounts, monkeypatch):
    log_in(client)
    old = cookie(client)
    client.post(REFRESH, headers=WEB)
    newest = cookie(client)

    later = clock.now() + timedelta(minutes=5)
    monkeypatch.setattr("app.auth.sessions.now", lambda: later)
    client.set_cookie("fika_refresh", old, path="/api/v1/auth")
    assert client.post(REFRESH, headers=WEB).status_code == 401

    # The copied token gave itself away: the real person's newest one stops
    # working too.
    client.set_cookie("fika_refresh", newest, path="/api/v1/auth")
    assert client.post(REFRESH, headers=WEB).status_code == 401


def test_a_cookie_older_than_30_days_has_expired(client, accounts, monkeypatch):
    log_in(client)
    later = clock.now() + timedelta(days=31)
    monkeypatch.setattr("app.auth.sessions.now", lambda: later)
    assert client.post(REFRESH, headers=WEB).status_code == 401


def test_logging_out_ends_the_session_and_clears_the_cookie(client, accounts):
    log_in(client)
    old = cookie(client)
    response = client.post(LOGOUT, headers=WEB)
    assert response.status_code == 204
    assert "fika_refresh=;" in response.headers["Set-Cookie"]
    assert cookie(client) is None

    client.set_cookie("fika_refresh", old, path="/api/v1/auth")
    assert client.post(REFRESH, headers=WEB).status_code == 401


def test_logging_out_without_a_session_is_fine(client):
    assert client.post(LOGOUT, headers=WEB).status_code == 204


def test_logging_out_on_one_device_keeps_the_others(client, app, accounts):
    other = app.test_client()
    log_in(client)
    log_in(other)
    client.post(LOGOUT, headers=WEB)
    assert other.post(REFRESH, headers=WEB).status_code == 200


def test_an_expired_access_token_says_so(client, app, accounts):
    with app.app_context():
        from app.extensions import db

        user = db.session.scalar(db.select(User).where(User.email == "parent@example.com"))
        token = create_access_token(
            identity=str(user.id),
            additional_claims={"role": "parent"},
            expires_delta=timedelta(seconds=-1),
        )
    response = client.get("/api/v1/me", headers=bearer(token))
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "TOKEN_EXPIRED"


@pytest.mark.parametrize("is_active", [False])
def test_a_closed_account_cant_refresh(client, accounts, is_active):
    from app.extensions import db

    log_in(client)
    user = db.session.scalar(db.select(User).where(User.email == "parent@example.com"))
    user.is_active = is_active
    db.session.commit()
    assert client.post(REFRESH, headers=WEB).status_code == 401
