"""Fee settings and real fees on the screens (Module 7, Part 1, Step 5), on
the sample school: 179 students on routes, billed for Term 1 · 2027."""

from datetime import datetime

import pytest

from app.extensions import db
from app.models import Plan, Stage, Student, Term
from conftest import bearer, log_in
from contract import assert_matches_contract

API = "/api/v1"
TERM_1 = {
    "opens": "2027-01-04",
    "closes": "2027-04-01",
    "fee": 15000,
    "dueDates": ["2027-01-01", "2027-02-01", "2027-03-01"],
}


def on(clock, when):
    clock.at = datetime.fromisoformat(when)


def expected_fees():
    """Both ways pays 15,000, one way 7,500."""
    plans = db.session.scalars(db.select(Student.plan).where(Student.stage == Stage.ON_ROUTE))
    return sum(15000 if plan == Plan.BOTH else 7500 for plan in plans)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/admin/fee-settings"),
        ("post", "/admin/terms/2027-1/preview"),
        ("put", "/admin/terms/2027-1"),
    ],
)
def test_only_the_office_changes_fees(client, office_headers, method, path):
    assert getattr(client, method)(API + path, json=TERM_1).status_code == 401
    parent = bearer(log_in(client))
    assert getattr(client, method)(API + path, json=TERM_1, headers=parent).status_code == 403


# ── GET /admin/fee-settings ───────────────────────────────────────────────


def test_fee_settings_list_the_current_terms_year(client, office_headers):
    response = client.get(f"{API}/admin/fee-settings", headers=office_headers)
    assert_matches_contract(response, "/admin/fee-settings")
    settings = response.get_json()
    assert [(t["id"], t["name"], t["status"]) for t in settings["terms"]] == [
        ("2027-1", "Term 1 · 2027", "upcoming"),
        ("2027-2", "Term 2 · 2027", "upcoming"),
        ("2027-3", "Term 3 · 2027", "upcoming"),
    ]
    assert settings["billedCount"] == 179
    assert settings["rules"] == {"graceDays": 3, "newStudentDays": 7}


def test_in_term_the_term_is_current(client, office_headers, clock):
    on(clock, "2027-01-10T10:00:00+03:00")
    terms = client.get(f"{API}/admin/fee-settings", headers=office_headers).get_json()["terms"]
    assert terms[0]["status"] == "current"


# ── POST /admin/terms/{id}/preview ───────────────────────────────────────


def preview(client, headers, term_id="2027-1", **change):
    response = client.post(
        f"{API}/admin/terms/{term_id}/preview", json={**TERM_1, **change}, headers=headers
    )
    assert_matches_contract(response, "/admin/terms/{termId}/preview", "post")
    return response


def test_the_preview_counts_overdue_now_and_after(client, office_headers, clock):
    # 10 Jan 2027: nobody has paid the first third, due 1 Jan.
    on(clock, "2027-01-10T10:00:00+03:00")
    found = preview(client, office_headers, dueDates=["2027-01-15", "2027-02-01"])
    assert found.get_json() == {"overdueNow": 179, "overdueAfter": 0}
    assert db.session.get(Term, "2027-1").due_dates[0].isoformat() == "2027-01-01"  # not saved


def test_the_preview_of_a_later_term_is_zero(client, office_headers):
    later = {"opens": "2027-04-26", "closes": "2027-07-30", "dueDates": ["2027-05-01"]}
    assert preview(client, office_headers, "2027-2", **later).get_json() == {
        "overdueNow": 0,
        "overdueAfter": 0,
    }


def test_the_preview_checks_the_form(client, office_headers):
    found = preview(client, office_headers, fee="15001").get_json()["error"]
    assert found["fields"] == {"fee": "Use an even amount, so the one-way fee is whole shillings"}


# ── PUT /admin/terms/{id} ─────────────────────────────────────────────────


def save(client, headers, term_id="2027-1", **change):
    response = client.put(
        f"{API}/admin/terms/{term_id}", json={**TERM_1, **change}, headers=headers
    )
    assert_matches_contract(response, "/admin/terms/{termId}", "put")
    return response


def test_saving_changes_the_term_and_every_balance(client, office_headers):
    response = save(client, office_headers, fee="18,000", dueDates=["2027-01-01", "2027-02-01"])
    assert response.status_code == 200
    assert response.get_json() == {
        "id": "2027-1",
        "name": "Term 1 · 2027",
        "opens": "2027-01-04",
        "closes": "2027-04-01",
        "fee": 18000,
        "dueDates": ["2027-01-01", "2027-02-01"],
    }
    response = client.get(f"{API}/admin/students/wanjiku", headers=office_headers)
    wanjiku = response.get_json()["student"]
    assert wanjiku["fees"]["fee"] == 18000
    assert wanjiku["fees"]["amountDue"] == 9000  # half, due 1 Jan


def test_terms_cant_overlap(client, office_headers):
    response = save(client, office_headers, closes="2027-04-30")
    assert response.status_code == 409
    assert response.get_json()["error"] == {
        "code": "TERMS_OVERLAP",
        "message": "These dates overlap Term 2 · 2027 (26 Apr – 30 Jul).",
        "fields": None,
    }


def test_a_closed_term_cant_change(client, office_headers):
    term_3 = {"opens": "2026-08-31", "closes": "2026-10-23", "dueDates": ["2026-09-01"]}
    response = save(client, office_headers, "2026-3", **term_3)
    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "TERM_CLOSED"
    assert response.get_json()["error"]["message"] == (
        "Term 3 · 2026 has closed, so it can't be changed."
    )


def test_a_missing_term(client, office_headers):
    response = save(client, office_headers, "2031-1")
    assert response.status_code == 404
    assert response.get_json()["error"]["message"] == "We could not find that term."


def test_every_date_problem_at_once(client, office_headers):
    response = save(client, office_headers, dueDates=["2027-02-01", "2027-01-15"])
    assert response.status_code == 422
    assert response.get_json()["error"]["fields"] == {
        "dueDates.1": "Make this after the instalment before"
    }


# ── Fees on the other screens ─────────────────────────────────────────────


def test_the_parent_sees_this_terms_price(client, office_headers):
    response = client.get(f"{API}/parent/term", headers=bearer(log_in(client)))
    assert_matches_contract(response, "/parent/term")
    assert response.get_json()["id"] == "2027-1"


def test_the_dashboard_counts_fees_and_flags(client, office_headers, clock):
    stats = client.get(f"{API}/admin/overview", headers=office_headers).get_json()["stats"]
    assert (stats["feesCollected"], stats["feesExpected"], stats["flagged"]) == (
        0,
        expected_fees(),
        0,
    )

    # 5 Jan 2027: the first third was due 1 Jan; the grace period ended 4 Jan.
    on(clock, "2027-01-05T10:00:00+03:00")
    response = client.get(f"{API}/admin/overview", headers=office_headers)
    assert_matches_contract(response, "/admin/overview")
    overview = response.get_json()
    assert overview["stats"]["flagged"] == 179
    fees = next(item for item in overview["attention"] if item["kind"] == "fees")
    assert fees["title"] == "179 accounts past the grace period"
    assert fees["action"] == {"label": "Review accounts", "to": "/admin/students?fees=overdue"}


def test_students_filter_by_fees(client, office_headers, clock):
    def matching(fees):
        response = client.get(
            f"{API}/admin/students", query_string={"fees": fees}, headers=office_headers
        )
        return response.get_json()["matching"]

    assert (matching("upcoming"), matching("overdue"), matching("paid")) == (179, 0, 0)
    on(clock, "2027-01-02T10:00:00+03:00")
    assert (matching("upcoming"), matching("overdue")) == (0, 179)
    counts = client.get(f"{API}/admin/students", headers=office_headers).get_json()["counts"]
    assert counts["flagged"] == 0  # still in the grace period


def test_a_child_waiting_for_a_route_isnt_billed(client, office_headers):
    wanjiku = db.session.get(Student, "wanjiku")
    wanjiku.stage = Stage.NEEDS_ROUTE
    wanjiku.morning_route_id = wanjiku.evening_route_id = None
    db.session.commit()
    response = client.get(f"{API}/admin/students/wanjiku", headers=office_headers)
    found = response.get_json()["student"]
    assert found["fees"] == {"status": "not-billed", "fee": 0, "paid": 0, "balance": 0}
