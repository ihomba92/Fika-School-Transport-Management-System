"""The Fleet request bodies: the same cases as the front end's
src/lib/validation/ tests (trip-time, bus and driver schemas), plus `run`,
which only the server checks."""

from datetime import time

import pytest
from marshmallow import ValidationError
from test_photos import upload

from app.errors import _first_messages
from app.fleet.schemas import BusSchema, DriverSchema, RouteSchema, ShiftSchema, TripTimeSchema
from app.models import Run

VALID = {
    "name": " Junior pickup ",
    "run": "morning",
    "time": "08:00",
    "firstGrade": "PP1",
    "lastGrade": "Grade 3",
}


def messages(values):
    """The first message per field, as the API returns them."""
    with pytest.raises(ValidationError) as caught:
        TripTimeSchema().load(values)
    return {field: errors[0] for field, errors in caught.value.messages.items()}


def test_accepts_a_trip_time_and_tidies_the_name():
    assert TripTimeSchema().load(VALID) == {
        "name": "Junior pickup",
        "run": Run.MORNING,
        "starts_at": time(8, 0),
        "first_grade": "PP1",
        "last_grade": "Grade 3",
    }


def test_needs_a_name_and_a_real_time():
    assert messages({**VALID, "name": "  ", "time": "8am"}) == {
        "name": "Give the trip time a name, such as Junior pickup",
        "time": "Enter a time, such as 06:00",
    }
    assert messages({**VALID, "time": "24:00"}) == {"time": "Enter a time, such as 06:00"}


def test_a_name_of_at_most_40_characters():
    assert messages({**VALID, "name": "x" * 41}) == {"name": "Use at most 40 characters"}


def test_needs_the_grades_in_order():
    assert messages({**VALID, "firstGrade": "Grade 4", "lastGrade": "Grade 3"}) == {
        "lastGrade": "The last grade must come after the first"
    }


def test_needs_real_grades_and_a_run():
    assert messages({**VALID, "firstGrade": "Form 1", "run": "noon"}) == {
        "firstGrade": "Choose the first grade",
        "run": "Choose pickup or drop-off",
    }


def test_every_field_is_required():
    assert messages({}) == {
        "name": "Give the trip time a name, such as Junior pickup",
        "run": "Choose pickup or drop-off",
        "time": "Enter a time, such as 06:00",
        "firstGrade": "Choose the first grade",
        "lastGrade": "Choose the last grade",
    }


# ── Buses: the cases of src/lib/validation/bus-schemas.test.js ────────────


VALID_BUS = {"plate": "kdh 731m", "seats": "33"}


def bus_errors(values):
    with pytest.raises(ValidationError) as caught:
        BusSchema().load({**VALID_BUS, **values})
    return {field: errors[0] for field, errors in caught.value.messages.items()}


def test_tidies_the_plate_and_turns_seats_into_a_number():
    assert BusSchema().load(VALID_BUS) == {"plate": "KDH 731M", "seats": 33}
    assert BusSchema().load({"plate": "KDH 731M", "seats": 33})["seats"] == 33


def test_rejects_plates_that_are_not_kenyan_plates():
    assert bus_errors({"plate": "ABC 123"}) == {"plate": "Use the format KDA 482K"}
    assert bus_errors({"plate": ""}) == {"plate": "Enter the number plate"}


def test_keeps_seats_to_whole_numbers_in_a_sensible_range():
    assert bus_errors({"seats": ""}) == {"seats": "Enter the number of seats"}
    assert bus_errors({"seats": "forty"}) == {"seats": "Enter the number of seats"}
    assert bus_errors({"seats": "33.5"}) == {"seats": "Use a whole number"}
    assert bus_errors({"seats": "8"}) == {"seats": "A bus has at least 14 seats"}
    assert bus_errors({"seats": "120"}) == {"seats": "Check the seats: at most 70"}


def test_reports_every_bus_problem_at_once():
    assert list(bus_errors({"plate": "", "seats": ""})) == ["plate", "seats"]


# ── Drivers: the cases of src/lib/validation/driver-schemas.test.js ───────


def valid_driver():
    return {
        "photo": upload(),
        "fullName": "Agnes Chebet",
        "email": " Agnes@Example.com ",
        "phone": "0711 222 333",
        "licence": "dl-0777-2022",
    }


def test_tidies_email_phone_and_licence_number(app):
    driver = DriverSchema().load(valid_driver())
    assert driver["full_name"] == "Agnes Chebet"
    assert driver["email"] == "agnes@example.com"
    assert driver["phone"] == "+254711222333"
    assert driver["licence"] == "DL-0777-2022"
    assert driver["photo"][:4] == b"RIFF"  # the cleaned WebP, ready to store


def test_needs_a_photo_and_reports_it_with_the_other_problems(app):
    with pytest.raises(ValidationError) as caught:
        DriverSchema().load({**valid_driver(), "photo": None, "email": "", "licence": ""})
    assert caught.value.messages == {
        "photo": ["Add a recent photo"],
        "email": ["Enter the driver's email address"],
        "licence": ["Enter the driving licence number"],
    }


def test_a_bad_photo_gets_the_photo_rules_message(app):
    not_a_photo = upload(data=b"just some text", name="photo.jpg")
    with pytest.raises(ValidationError) as caught:
        DriverSchema().load({**valid_driver(), "photo": not_a_photo})
    assert caught.value.messages == {"photo": ["Use a JPEG, PNG or WebP photo"]}


def test_every_driver_field_is_required(app):
    with pytest.raises(ValidationError) as caught:
        DriverSchema().load({})
    assert caught.value.messages == {
        "photo": ["Add a recent photo"],
        "fullName": ["Enter the driver's full name"],
        "email": ["Enter the driver's email address"],
        "phone": ["Enter the driver's phone number"],
        "licence": ["Enter the driving licence number"],
    }


# ── Routes: the cases of src/lib/validation/route-schema.test.js ──────────


def stop(name, time, position=(-1.29, 36.78)):
    return {
        "name": name,
        "landmark": "",
        "time": time,
        "position": list(position) if position else None,
    }


VALID_ROUTE = {
    "name": " Kileleshwa route ",
    "stops": [stop("Kileleshwa depot", "06:20"), stop("Mandera Rd", "06:30")],
    "schoolTime": "07:10",
}


def route_errors(values):
    """The 422's fields, flattened as the API sends them."""
    with pytest.raises(ValidationError) as caught:
        RouteSchema().load({**VALID_ROUTE, **values})
    return _first_messages(caught.value.messages)


def test_accepts_a_route_and_trims_the_name():
    route = RouteSchema().load(VALID_ROUTE)
    assert route["name"] == "Kileleshwa route"
    # Times come from the map (decided 9 Dec 2026): sent ones are dropped.
    assert "school_time" not in route
    assert route["stops"][0] == {
        "id": None,
        "name": "Kileleshwa depot",
        "landmark": None,
        "position": [-1.29, 36.78],
        "stretch": None,  # left out: a kept stop keeps its own, a new one is on 1
    }


def test_keeps_a_saved_stops_id_and_ignores_what_the_editor_adds():
    sent = {**VALID_ROUTE, "stops": [{**stop("Depot", "06:20"), "id": "depot", "studentCount": 4}]}
    assert RouteSchema().load(sent)["stops"][0]["id"] == "depot"


def test_needs_every_stop_on_the_map_and_ignores_the_times_sent():
    # Times out of order no longer matter: the map times every stop.
    assert route_errors(
        {
            "stops": [stop("Depot", "06:20", None), stop("Mandera Rd", "06:20")],
            "schoolTime": "06:10",
        }
    ) == {"stops.0.position": "Place the stop on the map"}


def test_a_route_needs_no_times_at_all():
    sent = {"name": "Kileleshwa route", "stops": [{"name": "Depot", "position": [-1.29, 36.78]}]}
    assert RouteSchema().load(sent)["stops"][0]["name"] == "Depot"


def test_reports_a_missing_name_together_with_the_other_problems():
    assert set(route_errors({"name": "", "stops": [stop("Depot", "6:20", None)]})) == {
        "name",
        "stops.0.time",
        "stops.0.position",
    }


def test_needs_at_least_one_stop():
    assert route_errors({"stops": []}) == {"stops": "Add at least one stop"}


def test_a_stop_off_the_map_is_not_on_the_map():
    assert route_errors({"stops": [stop("Depot", "06:20", (95, 36.78))]}) == {
        "stops.0.position": "Place the stop on the map"
    }


# ── Shifts ────────────────────────────────────────────────────────────────


def test_a_shift_is_a_list_of_buses_with_an_optional_driver_and_route():
    sent = {
        "rows": [
            {"busId": "bus-01", "driverId": "mary", "routeId": "route-lavington"},
            {"busId": "bus-08", "driverId": None, "routeId": ""},
            {"busId": "bus-02"},
        ]
    }
    assert ShiftSchema().load(sent)["rows"] == [
        {"bus_id": "bus-01", "driver_id": "mary", "route_id": "route-lavington", "stretch": 1},
        {"bus_id": "bus-08", "driver_id": None, "route_id": None, "stretch": 1},
        {"bus_id": "bus-02", "driver_id": None, "route_id": None, "stretch": 1},
    ]


def test_an_empty_list_clears_the_shift():
    assert ShiftSchema().load({"rows": []}) == {"rows": []}


def test_each_bus_once_and_every_row_names_its_bus():
    with pytest.raises(ValidationError) as caught:
        ShiftSchema().load({"rows": [{"busId": "bus-01"}, {"busId": "bus-01"}]})
    assert _first_messages(caught.value.messages) == {
        "rows.1.busId": "Each bus can be in a shift only once"
    }
    with pytest.raises(ValidationError) as caught:
        ShiftSchema().load({"rows": [{"driverId": "mary"}]})
    assert _first_messages(caught.value.messages) == {"rows.0.busId": "Choose a bus"}
    with pytest.raises(ValidationError) as caught:
        ShiftSchema().load({})
    assert _first_messages(caught.value.messages) == {"rows": "Send the shift's rows"}
