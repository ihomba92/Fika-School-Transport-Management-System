from conftest import bearer, log_in
from contract import assert_matches_contract


def test_me_is_the_signed_in_account(client, accounts):
    token = log_in(client, "admin@example.com")
    response = client.get("/api/v1/me", headers=bearer(token))
    assert_matches_contract(response, "/me")
    assert response.get_json()["name"] == "Grace Wanjiru"


def test_the_language_choice_is_saved_on_the_account(client, accounts):
    token = log_in(client)
    response = client.patch("/api/v1/me", json={"language": "sw"}, headers=bearer(token))
    assert response.status_code == 200
    assert_matches_contract(response, "/me", "patch")
    assert client.get("/api/v1/me", headers=bearer(token)).get_json()["language"] == "sw"


def test_only_english_or_kiswahili(client, accounts):
    token = log_in(client)
    response = client.patch("/api/v1/me", json={"language": "fr"}, headers=bearer(token))
    assert response.status_code == 422


def test_health(client):
    response = client.get("/api/v1/health")
    assert_matches_contract(response, "/health")
    assert response.get_json() == {"status": "ok"}


def test_unknown_paths_answer_in_the_error_format(client):
    response = client.get("/api/v1/nothing-here")
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "NOT_FOUND"
