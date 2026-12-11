"""Fee settings (api/openapi.yaml, Admin · Payments): the year's terms,
a preview of a change, and saving it (FR-6.1)."""

from flask import Blueprint, request

from app.clock import now
from app.errors import ApiError
from app.extensions import db
from app.models import Role, Term, overlapping_term
from app.payments.billing import fee_book, preview_term
from app.payments.fees import GRACE_DAYS, NAIROBI, NEW_STUDENT_DAYS, term_json
from app.payments.schemas import TermFormSchema
from app.security import role_required

bp = Blueprint("fee_settings", __name__, url_prefix="/api/v1")
admin_only = role_required(Role.ADMIN)


def nairobi_today():
    return now().astimezone(NAIROBI).date()


def short_day(day):
    return f"{day.day} {day.strftime('%b')}"


def term_or_404(term_id):
    term = db.session.get(Term, term_id)
    if term is None:
        raise ApiError(404, "NOT_FOUND", "We could not find that term.")
    return term


def open_term_or_409(term_id, today):
    term = term_or_404(term_id)
    if term.status(today) == "closed":
        raise ApiError(409, "TERM_CLOSED", f"{term.name} has closed, so it can't be changed.")
    return term


def checked_form():
    return TermFormSchema().load(request.get_json(silent=True) or {})


@bp.get("/admin/fee-settings")
@admin_only
def get_fee_settings():
    book = fee_book(nairobi_today())
    year = book.term.year if book.term else book.today.year
    terms = db.session.scalars(db.select(Term).where(Term.year == year).order_by(Term.opens))
    return {
        "terms": [{**term_json(t), "status": t.status(book.today)} for t in terms],
        "billedCount": book.totals()["billed"],
        "rules": {"graceDays": GRACE_DAYS, "newStudentDays": NEW_STUDENT_DAYS},
    }


@bp.post("/admin/terms/<term_id>/preview")
@admin_only
def preview_term_change(term_id):
    """How many students are overdue now, and would be with the new values.
    Only the current term bills anyone, so any other term answers 0 and 0."""
    book = fee_book(nairobi_today())
    term = open_term_or_409(term_id, book.today)
    values = checked_form()
    if book.term is None or term.id != book.term.id:
        return {"overdueNow": 0, "overdueAfter": 0}
    return {
        "overdueNow": book.overdue_count(),
        "overdueAfter": book.overdue_count(preview_term(values)),
    }


@bp.put("/admin/terms/<term_id>")
@admin_only
def save_term(term_id):
    """Terms can't overlap and a closed term can't change. Balances follow
    at once: they are worked out from the term whenever they're shown."""
    book = fee_book(nairobi_today())
    term = open_term_or_409(term_id, book.today)
    values = checked_form()
    other = overlapping_term(values["opens"], values["closes"], except_id=term.id)
    if other is not None:
        raise ApiError(
            409,
            "TERMS_OVERLAP",
            f"These dates overlap {other.name} "
            f"({short_day(other.opens)} – {short_day(other.closes)}).",
        )
    term.opens, term.closes = values["opens"], values["closes"]
    term.fee, term.due_dates = values["fee"], values["due_dates"]
    db.session.commit()
    return term_json(term)
