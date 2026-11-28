import structlog
from structlog.testing import capture_logs as _capture_logs

from conftest import WEB, bearer, log_in


def capture_logs():
    """The log entries written meanwhile, with the request's fields
    (request_id, user_id) merged in as in the real log."""
    return _capture_logs(processors=[structlog.contextvars.merge_contextvars])


def requests_in(logs):
    return [entry for entry in logs if entry["event"] == "request"]


def test_each_request_is_logged_with_its_outcome(client):
    with capture_logs() as logs:
        client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "x"})
    [entry] = requests_in(logs)
    assert entry["method"] == "POST"
    assert entry["path"] == "/api/v1/auth/login"
    assert entry["status"] == 401
    assert entry["duration_ms"] >= 0
    assert entry["log_level"] == "info"


def test_every_line_of_a_request_shares_its_request_id(client, accounts):
    with capture_logs() as logs:
        response = client.post(
            "/api/v1/auth/login", json={"email": "parent@example.com", "password": "Fika2026!"}
        )
    request_id = response.headers["X-Request-ID"]
    assert len(request_id) == 32
    events = {entry["event"]: entry for entry in logs}
    assert events["login.succeeded"]["request_id"] == request_id
    assert events["request"]["request_id"] == request_id
    assert events["login.succeeded"]["role"] == "parent"


def test_a_callers_request_id_is_kept(client):
    response = client.get("/api/v1/health", headers={"X-Request-ID": "phone-7f3a9c21"})
    assert response.headers["X-Request-ID"] == "phone-7f3a9c21"
    odd = client.get("/api/v1/health", headers={"X-Request-ID": "<script>"})
    assert odd.headers["X-Request-ID"] != "<script>"


def test_signed_in_requests_name_the_user_not_their_email(client, accounts):
    token = log_in(client, "driver@example.com")
    with capture_logs() as logs:
        client.get("/api/v1/me", headers=bearer(token))
    [entry] = requests_in(logs)
    assert entry["role"] == "driver"
    assert len(entry["user_id"]) == 36


def test_no_secret_or_personal_detail_reaches_the_log(client, accounts):
    with capture_logs() as logs:
        client.post(
            "/api/v1/auth/login", json={"email": "parent@example.com", "password": "wrong-Pa55!"}
        )
        token = log_in(client)
        client.get("/api/v1/me", headers=bearer(token))
        client.post("/api/v1/auth/refresh", headers=WEB)
        client.get("/api/v1/auth/verify-email?token=secret-one-time-token")
    text = repr(logs)
    for secret in (
        "wrong-Pa55!",
        "Fika2026!",
        "parent@example.com",
        token,
        "secret-one-time-token",
    ):
        assert secret not in text


def test_a_reused_refresh_cookie_is_logged_as_a_warning(client, accounts, monkeypatch):
    from datetime import timedelta

    from app import clock

    log_in(client)
    old = client.get_cookie("fika_refresh", path="/api/v1/auth").value
    client.post("/api/v1/auth/refresh", headers=WEB)
    later = clock.now() + timedelta(minutes=5)
    monkeypatch.setattr("app.auth.sessions.now", lambda: later)
    client.set_cookie("fika_refresh", old, path="/api/v1/auth")
    with capture_logs() as logs:
        client.post("/api/v1/auth/refresh", headers=WEB)
    [warning] = [entry for entry in logs if entry["event"] == "session.reuse_detected"]
    assert warning["log_level"] == "warning"


def test_a_crash_is_logged_with_its_request_id_and_answers_500():
    from app import create_app

    app = create_app("testing")  # its own app: routes can't be added after use

    @app.get("/api/v1/test-crash")
    def crash():
        raise RuntimeError("boom")

    with capture_logs() as logs:
        response = app.test_client().get("/api/v1/test-crash")
    assert response.status_code == 500
    assert response.get_json()["error"]["message"] == "Something went wrong. Try again."
    [error] = [entry for entry in logs if entry["event"] == "unhandled_error"]
    assert error["request_id"] == response.headers["X-Request-ID"]
    assert error["error"] == "RuntimeError"
