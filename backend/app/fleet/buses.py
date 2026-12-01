"""Bus rules, ported from the front end's src/lib/fleet.js and the plate
tidying in src/lib/validation/bus-schemas.js (FR-3.9).

Tested with the same cases in tests/test_bus_rules.py.
"""

import re

# Kenyan number plates: K, two letters, three digits, a letter (KDA 482K).
PLATE_PATTERN = re.compile(r"^K[A-Z]{2} \d{3}[A-Z]$")


def tidy_plate(value):
    """' k d h 7 3 1 m ' → 'KDH 731M': upper case, one space after the third character."""
    compact = re.sub(r"\s", "", value).upper()
    return f"{compact[:3]} {compact[3:]}" if len(compact) > 3 else compact


def same_plate(a, b):
    """Plates are compared without spaces or case: 'kda482k' is KDA 482K."""

    def key(plate):
        return re.sub(r"\s", "", plate).upper()

    return key(a) == key(b)


def next_bus_number(numbers):
    """The next free bus number: 'Bus 10' after 'Bus 09'; 'Bus 01' for the first.

    `numbers` are the existing buses' numbers, such as ['Bus 01', 'Bus 09'].
    """
    highest = max([0, *(int(re.sub(r"\D", "", n) or 0) for n in numbers)])
    return f"Bus {highest + 1:02d}"


def bus_id(number):
    """'Bus 09' → 'bus-09', the front end's id for that bus."""
    digits = re.sub(r"\D", "", number)
    return f"bus-{digits}"
