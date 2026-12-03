"""School terms and their fees (FR-6). Until Module 7 gives the office its
Fee settings screen, the terms are the front end's src/data/fee-settings.js
(decided 3 Dec 2026). Dates are Nairobi dates; money is whole shillings."""

from datetime import date

TERMS = [
    {
        "id": "2026-1",
        "name": "Term 1",
        "opens": "2026-01-05",
        "closes": "2026-04-02",
        "fee": 15000,
        "dueDates": ["2026-01-01", "2026-02-01", "2026-03-01"],
    },
    {
        "id": "2026-2",
        "name": "Term 2",
        "opens": "2026-04-27",
        "closes": "2026-07-31",
        "fee": 15000,
        "dueDates": ["2026-05-01", "2026-06-01", "2026-07-01"],
    },
    {
        "id": "2026-3",
        "name": "Term 3",
        "opens": "2026-08-31",
        "closes": "2026-10-23",
        "fee": 15000,
        "dueDates": ["2026-09-01", "2026-10-01"],
    },
]


def current_term(today):
    """The term that has opened most recently by `today` (the last one stays
    current through the holiday after it); the first term before any opens."""
    opened = [t for t in TERMS if date.fromisoformat(t["opens"]) <= today]
    return opened[-1] if opened else TERMS[0]


def not_billed():
    """A child's fees until Module 7 bills them (decided 3 Dec 2026)."""
    return {"status": "not-billed", "fee": 0, "paid": 0, "balance": 0}
