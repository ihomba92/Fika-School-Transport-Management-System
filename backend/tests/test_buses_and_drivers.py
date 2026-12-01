"""Admin · Fleet, buses and drivers: POST /admin/buses, POST /admin/drivers
and GET /admin/fleet."""

import io
import re

import pytest
from PIL import Image

from app.cli import seed_sample_fleet
from app.extensions import db
from app.mail import outbox
from app.models import Role, User
from conftest import bearer, log_in
from contract import assert_matches_contract

BUSES = "/api/v1/admin/buses"
DRIVERS = "/api/v1/admin/drivers"
FLEET = "/api/v1/admin/fleet"


@pytest.fixture
def uploads(app, tmp_path):
    """Photos go to a temporary folder, not backend/instance/uploads."""
    app.config["UPLOAD_FOLDER"] = str(tmp_path)
    return tmp_path


@pytest.fixture
def admin(client, accounts, trip_times):
    """Headers for the sample admin, with the trip times and sample fleet saved."""
    seed_sample_fleet()
    return bearer(log_in(client, "admin@example.com"))


def jpeg():
    buffer = io.BytesIO()
    Image.new("RGB", (800, 600), "teal").save(buffer, "JPEG")
    buffer.seek(0)
    return buffer


def driver_form(**changes):
    form = {
        "photo": (jpeg(), "agnes.jpg"),
        "fullName": "Agnes Chebet",
        "email": " Agnes@Example.com ",
        "phone": "0711 222 333",
        "licence": "dl-0777-2022",
    }
    return {**form, **changes}


def add_driver(client, headers, **changes):
    return client.post(
        DRIVERS, data=driver_form(**changes), headers=headers, content_type="multipart/form-data"
    )


# ── Who may call ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(("method", "path"), [("get", FLEET), ("post", BUSES), ("post", DRIVERS)])
def test_only_admins_manage_the_fleet(client, accounts, method, path):
    assert getattr(client, method)(path).status_code == 401
    driver = bearer(log_in(client, "driver@example.com"))
    assert getattr(client, method)(path, headers=driver).status_code == 403


# ── POST /admin/buses ─────────────────────────────────────────────────────


def test_adds_a_bus_numbered_after_the_highest(client, admin):
    response = client.post(BUSES, json={"plate": "kdh731m", "seats": 33}, headers=admin)
    assert response.status_code == 201
    assert_matches_contract(response, "/admin/buses", "post")
    assert response.get_json() == {
        "id": "bus-09",
        "number": "Bus 09",
        "plate": "KDH 731M",
        "seats": 33,
    }


def test_the_first_bus_is_bus_01(client, accounts):
    admin = bearer(log_in(client, "admin@example.com"))
    response = client.post(BUSES, json={"plate": "KDH 731M", "seats": 14}, headers=admin)
    assert response.get_json()["number"] == "Bus 01"


def test_a_plate_can_be_added_only_once(client, admin):
    response = client.post(BUSES, json={"plate": "kda 482k", "seats": 40}, headers=admin)
    assert response.status_code == 409
    assert_matches_contract(response, "/admin/buses", "post")
    assert response.get_json()["error"] == {
        "code": "PLATE_TAKEN",
        "message": "KDA 482K is already on the list as Bus 03.",
        "fields": None,
    }


def test_a_bad_bus_form_gets_a_message_per_field(client, admin):
    response = client.post(BUSES, json={"plate": "ABC 123", "seats": 8}, headers=admin)
    assert response.status_code == 422
    assert_matches_contract(response, "/admin/buses", "post")
    assert response.get_json()["error"]["fields"] == {
        "plate": "Use the format KDA 482K",
        "seats": "A bus has at least 14 seats",
    }


# ── POST /admin/drivers ───────────────────────────────────────────────────


def test_creates_a_driver_account_with_a_photo(client, admin, uploads):
    response = add_driver(client, admin)
    assert response.status_code == 201
    assert_matches_contract(response, "/admin/drivers", "post")
    driver = response.get_json()
    assert driver["name"] == "Agnes Chebet"
    assert driver["email"] == "agnes@example.com"
    assert driver["phone"] == "+254711222333"
    assert driver["licence"] == "DL-0777-2022"
    assert "/photos/drivers/" in driver["photoUrl"]

    user = db.session.scalar(db.select(User).where(User.email == "agnes@example.com"))
    assert user.role == Role.DRIVER
    assert user.password_hash is None  # chosen by the driver, from the email
    assert not user.is_verified
    assert (uploads / user.driver_profile.photo_key).is_file()


def test_the_new_driver_sets_a_password_from_the_email_and_logs_in(client, admin, uploads):
    add_driver(client, admin)
    assert [(email.to, email.subject) for email in outbox] == [
        ("agnes@example.com", "Your Fika driver account")
    ]
    assert "for 3 days" in outbox[0].text
    token = re.search(r"reset-password\?token=(\S+)", outbox[0].text).group(1)

    response = client.post(
        "/api/v1/auth/reset-password", json={"token": token, "password": "Barabara#2026"}
    )
    assert response.status_code == 204
    driver = log_in(client, "agnes@example.com", "Barabara#2026")
    me = client.get("/api/v1/me", headers=bearer(driver)).get_json()
    assert me["role"] == "driver"


def test_one_account_per_email(client, admin, uploads):
    response = add_driver(client, admin, email="driver@example.com")
    assert response.status_code == 409
    assert_matches_contract(response, "/admin/drivers", "post")
    assert response.get_json()["error"]["code"] == "EMAIL_TAKEN"
    assert response.get_json()["error"]["message"] == "A driver with this email already exists."

    parent = add_driver(client, admin, email="parent@example.com")
    assert parent.get_json()["error"]["message"] == "An account with this email already exists."
    assert outbox == []


def test_a_bad_photo_is_reported_with_the_other_problems(client, admin, uploads):
    response = add_driver(
        client, admin, photo=(io.BytesIO(b"not a picture"), "photo.jpg"), email="", licence=""
    )
    assert response.status_code == 422
    assert_matches_contract(response, "/admin/drivers", "post")
    assert response.get_json()["error"]["fields"] == {
        "photo": "Use a JPEG, PNG or WebP photo",
        "email": "Enter the driver's email address",
        "licence": "Enter the driving licence number",
    }
    assert list(uploads.iterdir()) == []  # nothing stored


# ── GET /admin/fleet ──────────────────────────────────────────────────────


def test_the_fleet_lists_every_bus_and_driver(client, admin):
    response = client.get(FLEET, headers=admin)
    assert response.status_code == 200
    assert_matches_contract(response, "/admin/fleet")
    fleet = response.get_json()

    assert fleet["shift"]["trip"]["id"].startswith("trip-")
    assert [t["id"] for t in fleet["trips"]][:2] == ["trip-senior-pickup", "trip-junior-pickup"]

    assert [b["number"] for b in fleet["buses"]] == [f"Bus 0{n}" for n in range(1, 9)]
    bus_03 = fleet["buses"][2]
    assert bus_03["plate"] == "KDA 482K"
    assert bus_03["load"] == {
        "trip-senior-pickup": 0,
        "trip-junior-pickup": 0,
        "trip-junior-dropoff": 0,
        "trip-senior-dropoff": 0,
    }
    assert bus_03["now"] == {"driver": None, "route": None}

    names = [d["name"] for d in fleet["drivers"]]
    assert len(names) == 8 and names == sorted(names)
    peter = next(d for d in fleet["drivers"] if d["name"] == "Peter Otieno")
    assert peter["licence"] == "DL-0482-2019"
    assert peter["photoUrl"] is None  # sample drivers have no photo
    assert peter["now"] is None
