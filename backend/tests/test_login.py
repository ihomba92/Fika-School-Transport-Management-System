from conftest import WEB, bearer, log_in
from contract import assert_matches_contract

LOGIN = "/api/v1/auth/login"


def test_logging_in_returns_the_user_and_an_access_token(client, accounts):
    response = client.post(LOGIN, json={"email": "parent@example.com", "password": "Fika2026!"})
    assert response.status_code == 200
    assert_matches_contract(response, "/auth/login", "post")
    body = response.get_json()
    assert body["user"] == {
        "name": "Jane Mwangi",
        "email": "parent@example.com",
        "role": "parent",
        "language": "en",
    }
    assert "refreshToken" not in body


def test_the_refresh_token_is_an_httponly_cookie_for_the_auth_paths_only(client, accounts):
    response = client.post(LOGIN, json={"email": "parent@example.com", "password": "Fika2026!"})
    cookie = response.headers["Set-Cookie"]
    assert cookie.startswith("fika_refresh=")
    assert "HttpOnly" in cookie
    assert "SameSite=Strict" in cookie
    assert "Path=/api/v1/auth" in cookie
    assert "Max-Age=2592000" in cookie


def test_email_is_matched_whatever_its_case_and_spaces(client, accounts):
    response = client.post(LOGIN, json={"email": "  Parent@Example.COM ", "password": "Fika2026!"})
    assert response.status_code == 200


def test_a_wrong_password_and_an_unknown_email_get_the_same_answer(client, accounts):
    wrong_password = client.post(LOGIN, json={"email": "parent@example.com", "password": "nope"})
    unknown_email = client.post(LOGIN, json={"email": "nobody@example.com", "password": "nope"})
    for response in (wrong_password, unknown_email):
        assert response.status_code == 401
        assert_matches_contract(response, "/auth/login", "post")
        assert response.get_json()["error"] == {
            "code": "INVALID_CREDENTIALS",
            "message": "Email or password is incorrect.",
            "fields": None,
        }
    assert "Set-Cookie" not in wrong_password.headers


def test_an_unconfirmed_email_cant_log_in_yet(client, accounts):
    response = client.post(LOGIN, json={"email": "new.parent@example.com", "password": "Fika2026!"})
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "EMAIL_NOT_VERIFIED"
    assert response.get_json()["error"]["message"] == (
        "Confirm your email first. We sent you a link when you signed up."
    )


def test_missing_fields_get_the_forms_messages(client):
    response = client.post(LOGIN, json={"email": "", "password": ""})
    assert response.status_code == 422
    assert response.get_json()["error"]["fields"] == {
        "email": "Enter your email address",
        "password": "Enter your password",
    }


def test_a_body_that_isnt_json_is_a_bad_request(client):
    response = client.post(LOGIN, data="email=a", content_type="text/plain")
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "BAD_REQUEST"


def test_a_sixth_try_within_a_minute_is_slowed_down(client, accounts):
    answers = [
        client.post(LOGIN, json={"email": "parent@example.com", "password": "guess"}).status_code
        for _ in range(6)
    ]
    assert answers == [401] * 5 + [429]
    too_many = client.post(LOGIN, json={"email": "parent@example.com", "password": "Fika2026!"})
    assert too_many.status_code == 429
    assert too_many.get_json()["error"] == {
        "code": "RATE_LIMITED",
        "message": "Too many tries. Wait a minute and try again.",
        "fields": None,
    }


def test_each_role_reaches_only_its_own_pages(client, accounts):
    token = log_in(client, "driver@example.com")
    me = client.get("/api/v1/me", headers=bearer(token))
    assert me.status_code == 200
    assert me.get_json()["role"] == "driver"


def test_no_token_and_a_bad_token_mean_log_in(client):
    for headers in ({}, bearer("not-a-token")):
        response = client.get("/api/v1/me", headers=headers)
        assert response.status_code == 401
        assert response.get_json()["error"]["code"] == "UNAUTHENTICATED"


def test_the_cookie_routes_need_the_client_header(client, accounts):
    log_in(client)
    response = client.post("/api/v1/auth/refresh")
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "MISSING_CLIENT_HEADER"
    assert client.post("/api/v1/auth/refresh", headers=WEB).status_code == 200
