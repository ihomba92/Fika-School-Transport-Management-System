import re

from app.extensions import db
from app.mail import outbox
from app.models import User
from conftest import WEB
from contract import assert_matches_contract

SIGNUP = "/api/v1/auth/signup"
NEW_PARENT = {
    "fullName": "Akinyi Odhiambo",
    "phone": "0712 345 678",
    "email": "Akinyi@Example.com",
    "password": "Safari#2026",
    "consent": True,
}


def link_in(email):
    return re.search(r"https?://\S+", email.text).group(0)


def test_a_parent_signs_up_and_is_sent_a_confirmation_link(client):
    response = client.post(SIGNUP, json=NEW_PARENT)
    assert response.status_code == 201
    assert_matches_contract(response, "/auth/signup", "post")
    assert response.get_json() == {"email": "akinyi@example.com"}

    user = db.session.scalar(db.select(User).where(User.email == "akinyi@example.com"))
    assert user.role.value == "parent"
    assert user.phone == "+254712345678"
    assert user.consent_version == "2026-11-27"
    assert user.password_hash != "Safari#2026"
    assert not user.is_verified

    assert [email.to for email in outbox] == ["akinyi@example.com"]
    assert link_in(outbox[0]).startswith("http://localhost:5173/api/v1/auth/verify-email?token=")


def test_opening_the_link_confirms_the_email_and_signs_in(client):
    client.post(SIGNUP, json=NEW_PARENT)
    link = link_in(outbox[0]).replace("http://localhost:5173", "")

    first = client.get(link)
    assert first.status_code == 302
    # Straight to their home page, signed in: no second log in.
    assert first.headers["Location"] == "http://localhost:5173/parent?welcome=1"
    assert "fika_refresh=" in first.headers["Set-Cookie"]
    restored = client.post("/api/v1/auth/refresh", headers=WEB)
    assert restored.status_code == 200
    assert restored.get_json()["user"]["email"] == "akinyi@example.com"

    login = client.post(
        "/api/v1/auth/login", json={"email": "akinyi@example.com", "password": "Safari#2026"}
    )
    assert login.status_code == 200


def test_the_link_works_once(app, client):
    client.post(SIGNUP, json=NEW_PARENT)
    link = link_in(outbox[0]).replace("http://localhost:5173", "")
    client.get(link)
    again = app.test_client().get(link)
    assert again.headers["Location"] == "http://localhost:5173/link-expired"
    assert "Set-Cookie" not in again.headers


def test_a_wrong_link_goes_to_link_expired(client):
    response = client.get("/api/v1/auth/verify-email?token=nope")
    assert response.headers["Location"] == "http://localhost:5173/link-expired"


def test_an_email_with_an_account_is_refused(client, accounts):
    response = client.post(SIGNUP, json={**NEW_PARENT, "email": "parent@example.com"})
    assert response.status_code == 409
    assert_matches_contract(response, "/auth/signup", "post")
    assert response.get_json()["error"]["message"] == (
        "An account with this email already exists. Try logging in."
    )


def test_each_field_is_checked_with_the_forms_messages(client):
    response = client.post(
        SIGNUP,
        json={
            "fullName": "J",
            "phone": "12345",
            "email": "jane@",
            "password": "short",
            "consent": False,
        },
    )
    assert response.status_code == 422
    assert_matches_contract(response, "/auth/signup", "post")
    assert response.get_json()["error"]["fields"] == {
        "fullName": "Enter your full name",
        "phone": "Enter a Kenyan mobile number, for example 712 345 678",
        "email": "Enter a valid email address",
        "password": "Use at least 8 characters",
        "consent": "Please agree to the terms and privacy notice to continue",
    }


def test_resending_the_link_never_reveals_who_has_an_account(client, accounts):
    for email in ("new.parent@example.com", "nobody@example.com", "parent@example.com"):
        response = client.post("/api/v1/auth/resend-verification", json={"email": email})
        assert response.status_code == 204
    # Only the unconfirmed account got an email.
    assert [email.to for email in outbox] == ["new.parent@example.com"]


def test_a_sixth_sign_up_within_a_minute_is_slowed_down(client):
    answers = [
        client.post(SIGNUP, json={**NEW_PARENT, "email": f"parent{n}@example.com"}).status_code
        for n in range(6)
    ]
    assert answers == [201] * 5 + [429]


def test_only_parents_can_sign_up(client):
    response = client.post(SIGNUP, json={**NEW_PARENT, "role": "admin"})
    assert response.status_code == 201
    user = db.session.scalar(db.select(User).where(User.email == "akinyi@example.com"))
    assert user.role.value == "parent"
