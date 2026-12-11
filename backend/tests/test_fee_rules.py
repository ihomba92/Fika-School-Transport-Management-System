"""Fee rules (Module 7, Part 1): the same cases as the front end's
src/lib/fees.test.js, then who is billed."""

from datetime import date, datetime
from types import SimpleNamespace

from app.models import Plan, Stage
from app.payments.fees import (
    due_dates_for,
    fee_status,
    fees_json,
    instalment_plan,
    is_flagged,
    plan_fee,
    split_into_instalments,
    student_fees,
)

SEP1, OCT1 = date(2026, 9, 1), date(2026, 10, 1)


def test_plan_fee_is_full_both_ways_and_half_one_way():
    assert plan_fee(15000, "both") == 15000
    assert plan_fee(15000, "morning") == 7500
    assert plan_fee(15000, Plan.EVENING) == 7500


def test_split_term_3_into_halves():
    assert split_into_instalments(7500, [SEP1, OCT1]) == [
        {"dueDate": SEP1, "amount": 3750},
        {"dueDate": OCT1, "amount": 3750},
    ]


def test_leftover_shillings_go_on_the_first_instalment():
    thirds = split_into_instalments(10000, ["a", "b", "c"])
    assert [i["amount"] for i in thirds] == [3334, 3333, 3333]


def status(paid, today):
    return fee_status(7500, paid, split_into_instalments(7500, [SEP1, OCT1]), today)


def test_paid_when_nothing_is_left():
    assert status(7500, date(2026, 10, 13)) == {"status": "paid", "balance": 0}


def test_shows_the_next_instalment_when_up_to_date():
    assert status(3750, date(2026, 9, 20)) == {
        "status": "upcoming",
        "balance": 3750,
        "amountDue": 3750,
        "dueDate": OCT1,
    }


def test_the_due_date_itself_is_on_time():
    assert status(3750, OCT1)["status"] == "upcoming"


def test_overdue_the_day_after_with_3_grace_days():
    assert status(5000, date(2026, 10, 13)) == {
        "status": "overdue",
        "balance": 2500,
        "amountDue": 2500,
        "dueDate": OCT1,
        "graceEndsOn": date(2026, 10, 4),
    }


def test_reports_the_earliest_missed_instalment():
    result = status(0, date(2026, 10, 13))
    assert result["dueDate"] == SEP1
    assert result["amountDue"] == 3750


def test_due_dates_for_a_student_there_from_the_start():
    assert due_dates_for([SEP1, OCT1], None) == [SEP1, OCT1]


def test_a_student_joining_mid_term_gets_7_days():
    assert due_dates_for([SEP1, OCT1], date(2026, 10, 13)) == [date(2026, 10, 20)] * 2
    assert due_dates_for([SEP1, OCT1], date(2026, 9, 10)) == [date(2026, 9, 17), OCT1]


def test_instalment_plan_adds_up_what_is_paid():
    assert instalment_plan(15000, [SEP1, OCT1]) == [
        {"dueDate": SEP1, "amount": 7500, "totalPaid": 7500},
        {"dueDate": OCT1, "amount": 7500, "totalPaid": 15000},
    ]


def test_flagged_only_after_the_grace_period():
    fees = status(0, date(2026, 9, 3))
    assert not is_flagged(fees, date(2026, 9, 4))  # the last grace day
    assert is_flagged(fees, date(2026, 9, 5))
    assert not is_flagged(status(7500, date(2026, 9, 5)), date(2026, 9, 5))


# ── Who is billed ────────────────────────────────────────────────────────
TERM = SimpleNamespace(fee=15000, due_dates=[SEP1, OCT1])
TODAY = date(2026, 9, 20)


def child(stage=Stage.ON_ROUTE, plan=Plan.BOTH, joined="2026-06-01T08:00:00+03:00"):
    return SimpleNamespace(
        stage=stage, plan=plan, joined_at=joined and datetime.fromisoformat(joined)
    )


def test_a_child_on_a_route_is_billed():
    assert student_fees(child(), TERM, TODAY) == {
        "fee": 15000,
        "paid": 0,
        "status": "overdue",
        "balance": 15000,
        "amountDue": 7500,
        "dueDate": SEP1,
        "graceEndsOn": date(2026, 9, 4),
    }


def test_a_one_way_child_pays_half():
    assert student_fees(child(plan=Plan.MORNING), TERM, TODAY, paid=3750)["status"] == "upcoming"


def test_a_child_waiting_for_a_route_is_not_billed():
    fees = student_fees(child(Stage.NEEDS_ROUTE), TERM, TODAY)
    assert fees == {"status": "not-billed", "fee": 0, "paid": 0, "balance": 0}


def test_unless_they_paid_or_were_taken_off_for_fees():
    assert student_fees(child(Stage.NEEDS_ROUTE), TERM, TODAY, paid=7500)["fee"] == 15000
    removed = student_fees(child(Stage.NEEDS_ROUTE), TERM, TODAY, removed_for_fees=True)
    assert removed["balance"] == 15000


def test_joining_in_nairobi_late_evening_counts_that_day():
    # 22:30 UTC on 12 Sep is 01:30 on 13 Sep in Nairobi: due 20 Sep.
    fees = student_fees(child(joined="2026-09-12T22:30:00+00:00"), TERM, date(2026, 9, 20))
    assert fees["status"] == "upcoming"
    assert fees["dueDate"] == date(2026, 9, 20)


def test_no_term_means_not_billed():
    assert student_fees(child(), None, TODAY)["status"] == "not-billed"


def test_fees_json_writes_dates():
    assert fees_json(student_fees(child(), TERM, TODAY))["graceEndsOn"] == "2026-09-04"
