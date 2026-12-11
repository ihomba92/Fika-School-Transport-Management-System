"""Fee rules, line for line from the front end's src/lib/fees.js (FR-6), so
both sides agree. Dates are Nairobi dates; money is whole shillings.

Who is billed (decided 11 Dec 2026): a child on a route, a child taken off
for unpaid fees (they still owe), and a child who has paid something this
term. Everyone else is `not-billed`."""

from datetime import timedelta
from zoneinfo import ZoneInfo

from app.models import Plan, Stage

NAIROBI = ZoneInfo("Africa/Nairobi")

# Days after a due date before an unpaid child is flagged for removal.
GRACE_DAYS = 3

# A child who joins a bus during the term gets this many days to pay any
# instalment that was already due when they joined.
NEW_STUDENT_DAYS = 7

# One-way plans pay half.
FEE_SHARE = {Plan.BOTH: 1, Plan.MORNING: 0.5, Plan.EVENING: 0.5}

NOT_BILLED = {"status": "not-billed", "fee": 0, "paid": 0, "balance": 0}


def due_dates_for(due_dates, joined_on):
    """`dueDatesFor`: due dates before joined_on + 7 days move to that day."""
    if joined_on is None:
        return list(due_dates)
    first_day = joined_on + timedelta(days=NEW_STUDENT_DAYS)
    return [first_day if due < first_day else due for due in due_dates]


def plan_fee(term_fee, plan):
    """`planFee`: the full fee both ways, half for one way. Term fees are even,
    so the half is whole shillings."""
    return int(term_fee * FEE_SHARE[Plan(plan)])


def split_into_instalments(total, due_dates):
    """`splitIntoInstalments`: equal parts; leftover shillings go on the first."""
    base, remainder = divmod(total, len(due_dates))
    return [
        {"dueDate": due, "amount": base + remainder if index == 0 else base}
        for index, due in enumerate(due_dates)
    ]


def instalment_plan(fee, due_dates):
    """`instalmentPlan`: each instalment with the total paid once it is."""
    total = 0
    plan = []
    for item in split_into_instalments(fee, due_dates):
        total += item["amount"]
        plan.append({**item, "totalPaid": total})
    return plan


def fee_status(fee, paid, instalments, today):
    """`feeStatus`: paid, upcoming (amountDue by dueDate) or overdue (a due
    date passed unpaid; graceEndsOn is 3 days after it). Dates stay dates."""
    balance = max(0, fee - paid)
    if balance == 0:
        return {"status": "paid", "balance": 0}

    # The first instalment the payments don't cover is the one overdue or
    # due next.
    running_total = 0
    for item in instalments:
        running_total += item["amount"]
        if paid >= running_total:
            continue
        amount_due = running_total - paid
        due = item["dueDate"]
        if due < today:
            return {
                "status": "overdue",
                "balance": balance,
                "amountDue": amount_due,
                "dueDate": due,
                "graceEndsOn": due + timedelta(days=GRACE_DAYS),
            }
        return {"status": "upcoming", "balance": balance, "amountDue": amount_due, "dueDate": due}

    # Unreachable while instalments add up to the fee; kept as a safe answer.
    return {"status": "upcoming", "balance": balance, "amountDue": balance, "dueDate": None}


def is_flagged(fees, today):
    """Overdue past the grace period: the office may take them off (FR-6.6)."""
    return fees["status"] == "overdue" and fees["graceEndsOn"] < today


def is_billed(student, paid=0, removed_for_fees=False):
    return student.stage == Stage.ON_ROUTE or removed_for_fees or paid > 0


def joined_on(student):
    if student.joined_at is None:
        return None
    return student.joined_at.astimezone(NAIROBI).date()


def student_fees(student, term, today, paid=0, removed_for_fees=False):
    """A child's fees in `term` on `today`, with dates still as dates. `term`
    may be any object with fee and due_dates, such as a Fee settings preview."""
    if term is None or not is_billed(student, paid, removed_for_fees):
        return dict(NOT_BILLED)
    fee = plan_fee(term.fee, student.plan)
    dues = due_dates_for(term.due_dates, joined_on(student))
    instalments = split_into_instalments(fee, dues)
    return {"fee": fee, "paid": paid, **fee_status(fee, paid, instalments, today)}


def fees_json(fees):
    """The contract's Fees: dates as YYYY-MM-DD."""
    return {
        key: value.isoformat() if hasattr(value, "isoformat") else value
        for key, value in fees.items()
    }


def term_json(term):
    return {
        "id": term.id,
        "name": term.name,
        "opens": term.opens.isoformat(),
        "closes": term.closes.isoformat(),
        "fee": term.fee,
        "dueDates": [due.isoformat() for due in term.due_dates],
    }
