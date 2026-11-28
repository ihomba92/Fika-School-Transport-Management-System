import pytest

from app.auth import google
from app.errors import ApiError
from app.extensions import db
from app.models import User
from contract import assert_matches_contract

GOOGLE = "/api/v1/auth/google"
JANE = {"sub": "google-123", "email": "jane.mwangi@gmail.com", "name": "Jane Mwangi"}


@pytest.fixture
def google_says(monkeypatch):
    """Pretend Google checked the credential and it belongs to `who`."""

    def pretend(who):
        def verify(credential):
            if credential != "good":
                raise google.INVALID
            return who

        monkeypatch.setattr(google, "verify_google_credential", verify)

    return pretend


def test_a_new_google_user_is_asked_to_complete_their_profile(client, google_says):
    google_says(JANE)
    response = client.post(GOOGLE, json={"credential": "good"})
    assert response.status_code == 200
    assert_matches_contract(response, "/auth/google", "post")
    body = response.get_json()
    assert body["needsProfile"] is True
    assert body["email"] == "jane.mwangi@gmail.com"

    done = client.post(
        "/api/v1/auth/complete-profile",
        json={
            "signupToken": body["signupToken"],
            "fullName": "Jane Mwangi",
            "phone": "0722118340",
            "consent": True,
        },
    )
    assert done.status_code == 201
    assert_matches_contract(done, "/auth/complete-profile", "post")
    assert done.get_json()["user"]["role"] == "parent"
    assert "fika_refresh=" in done.headers["Set-Cookie"]

    # Next time, Google signs them straight in.
    again = client.post(GOOGLE, json={"credential": "good"})
    assert "accessToken" in again.get_json()


def test_an_existing_account_with_the_same_email_is_linked(client, accounts, google_says):
    google_says({**JANE, "email": "parent@example.com"})
    response = client.post(GOOGLE, json={"credential": "good"})
    assert response.get_json()["user"]["email"] == "parent@example.com"
    user = db.session.scalar(db.select(User).where(User.email == "parent@example.com"))
    assert user.google_sub == "google-123"


def test_a_bad_credential_is_refused(client, google_says):
    google_says(JANE)
    response = client.post(GOOGLE, json={"credential": "forged"})
    assert response.status_code == 401
    assert_matches_contract(response, "/auth/google", "post")
    assert response.get_json()["error"]["code"] == "INVALID_GOOGLE_TOKEN"


def test_without_a_google_client_id_google_sign_in_is_off(client, app):
    with app.test_request_context():
        with pytest.raises(ApiError):
            google.verify_google_credential("anything")


def test_a_forged_signup_token_is_refused(client):
    response = client.post(
        "/api/v1/auth/complete-profile",
        json={
            "signupToken": "made-up",
            "fullName": "Jane Mwangi",
            "phone": "0722118340",
            "consent": True,
        },
    )
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "SIGNUP_EXPIRED"
