"""The bus rules: the same cases as the front end's src/lib/fleet.test.js and
the tidyPlate cases in src/lib/validation/bus-schemas.test.js."""

from app.fleet.buses import PLATE_PATTERN, bus_id, next_bus_number, same_plate, tidy_plate

# ── next_bus_number ───────────────────────────────────────────────────────


def test_numbers_after_the_highest_bus_with_two_digits():
    assert next_bus_number(["Bus 01", "Bus 09"]) == "Bus 10"
    assert next_bus_number([]) == "Bus 01"


def test_a_gap_in_the_numbers_is_not_filled():
    """Bus 02 may have been sold: the new bus doesn't take its number."""
    assert next_bus_number(["Bus 01", "Bus 03"]) == "Bus 04"


def test_the_id_follows_the_number():
    assert bus_id("Bus 09") == "bus-09"
    assert bus_id("Bus 10") == "bus-10"


# ── same_plate ────────────────────────────────────────────────────────────


def test_ignores_spaces_and_case():
    assert same_plate("kda482k", "KDA 482K")
    assert not same_plate("KDA 482K", "KDA 482L")


# ── tidy_plate ────────────────────────────────────────────────────────────


def test_tidies_any_way_of_typing_a_plate():
    assert tidy_plate("kdh731m") == "KDH 731M"
    assert tidy_plate(" K D H 7 3 1 M ") == "KDH 731M"


def test_only_tidied_kenyan_plates_match_the_pattern():
    assert PLATE_PATTERN.match(tidy_plate("kdh731m"))
    assert not PLATE_PATTERN.match(tidy_plate("ABC 123"))
    assert not PLATE_PATTERN.match(tidy_plate("KDH 731"))
