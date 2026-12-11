"""Every child's fees this term, worked out once per request (Module 7).

`fee_book()` loads the current term and what each child has paid, so a
page of students costs two queries, not two per student. Payments come
with Part 2 and removals for fees with Part 3; until then nobody has paid
or been removed."""

from types import SimpleNamespace

from flask import has_request_context, request

from app.extensions import db
from app.models import Stage, Student, current_term
from app.payments.fees import is_billed, is_flagged, student_fees


def paid_this_term(term):
    """{student id: shillings paid in `term`}. Payments come with Part 2."""
    return {}


def removed_for_fees_ids(term):
    """Students taken off their buses for unpaid fees. Part 3."""
    return set()


class FeeBook:
    def __init__(self, today, term=None):
        self.today = today
        self.term = term if term is not None else current_term(today)
        self.paid = paid_this_term(self.term) if self.term else {}
        self.removed = removed_for_fees_ids(self.term) if self.term else set()

    def fees(self, student, term=None):
        """A child's fees, dates as dates. `term` may be a preview of new values."""
        return student_fees(
            student,
            term or self.term,
            self.today,
            paid=self.paid.get(student.id, 0),
            removed_for_fees=student.id in self.removed,
        )

    def is_flagged(self, student):
        return is_flagged(self.fees(student), self.today)

    def billed_students(self):
        """Everyone billed this term: on a route, or paid, or removed for fees."""
        ids = set(self.paid) | self.removed
        condition = Student.stage == Stage.ON_ROUTE
        if ids:
            condition = condition | Student.id.in_(ids)
        students = db.session.scalars(db.select(Student).where(condition)).all()
        return [s for s in students if is_billed(s, self.paid.get(s.id, 0), s.id in self.removed)]

    def ids_with_status(self, status):
        """Ids of billed students whose fees are paid, upcoming or overdue."""
        return [s.id for s in self.billed_students() if self.fees(s)["status"] == status]

    def totals(self):
        billed = [(s, self.fees(s)) for s in self.billed_students()]
        flagged = [f for _, f in billed if is_flagged(f, self.today)]
        return {
            "expected": sum(f["fee"] for _, f in billed),
            "collected": sum(f["paid"] for _, f in billed),
            "flagged": len(flagged),
            "flaggedBalance": sum(f["balance"] for f in flagged),
            "billed": len(billed),
        }

    def overdue_count(self, term=None):
        return sum(1 for s in self.billed_students() if self.fees(s, term)["status"] == "overdue")


def fee_book(today):
    """The FeeBook for `today` (a Nairobi date, from the caller's clock),
    shared by everything in one request."""
    if not has_request_context():
        return FeeBook(today)
    # Kept on the request, not on `g`: the app context (and g) can outlive
    # one request, and the book's rows belong to that request's session.
    book = request.environ.get("fika.fee_book")
    if book is None or book.today != today:
        book = request.environ["fika.fee_book"] = FeeBook(today)
    return book


def preview_term(values):
    """The form's values as something student_fees can bill with."""
    return SimpleNamespace(fee=values["fee"], due_dates=values["due_dates"])
