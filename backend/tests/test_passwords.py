import re

from app.mail import outbox
from conftest import WEB, log_in
from contract import assert_matches_contract

FORGOT = "/api/v1/auth/forgot-password"
RESET = "/api/v1/auth/reset-password"


def token_in(email):
    return re.search(r"token=([\w-]+)", email.text).group(1)


def test_forgot_password_never_reveals_who_has_an_account(client, accounts):
    for email in ("parent@example.com", "nobody@example.com"):
        response = client.post(FORGOT, json={"email": email})
        assert response.status_code == 204
    assert [email.to for email in outbox] == ["parent@example.com"]
    assert "http://localhost:5173/reset-password?token=" in outbox[0].text


def test_a_new_password_works_and_signs_out_every_device(client, app, accounts):
    phone = app.test_client()
    log_in(phone)
    client.post(FORGOT, json={"email": "parent@example.com"})

    response = client.post(RESET, json={"token": token_in(outbox[0]), "password": "Kilimani#2027"})
    assert response.status_code == 204

    assert phone.post("/api/v1/auth/refresh", headers=WEB).status_code == 401
    log_in(client, "parent@example.com", "Kilimani#2027")
    old = client.post(
        "/api/v1/auth/login", json={"email": "parent@example.com", "password": "Fika2026!"}
    )
    assert old.status_code == 401


def test_a_reset_link_works_once(client, accounts):
    client.post(FORGOT, json={"email": "parent@example.com"})
    token = token_in(outbox[0])
    assert client.post(RESET, json={"token": token, "password": "Kilimani#2027"}).status_code == 204
    again = client.post(RESET, json={"token": token, "password": "Kilimani#2028"})
    assert again.status_code == 400
    assert_matches_contract(again, "/auth/reset-password", "post")
    assert again.get_json()["error"]["code"] == "LINK_EXPIRED"


def test_the_new_password_follows_the_rules(client, accounts):
    client.post(FORGOT, json={"email": "parent@example.com"})
    response = client.post(RESET, json={"token": token_in(outbox[0]), "password": "password1"})
    assert response.status_code == 422
    assert response.get_json()["error"]["fields"] == {
        "password": "Include at least one special character, such as ! @ # or ?"
    }


def test_resetting_confirms_an_unconfirmed_email(client, accounts):
    client.post(FORGOT, json={"email": "new.parent@example.com"})
    client.post(RESET, json={"token": token_in(outbox[0]), "password": "Kilimani#2027"})
    log_in(client, "new.parent@example.com", "Kilimani#2027")
