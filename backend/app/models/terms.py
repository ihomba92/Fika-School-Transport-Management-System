"""School terms (Module 7, decided 11 Dec 2026): kept in the database, so
the office changes dates, fees and due dates in Fee settings. A term's id
is its year and number (`2027-1`). Dates are Nairobi dates; money is whole
shillings."""

from datetime import date, datetime

from sqlalchemy import ARRAY, CheckConstraint, Date, DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db

# The terms every new database starts with (the migration and the tests add
# them). 2026 as the front end's src/data/fee-settings.js; 2027 as a
# starting point for the office to correct.
DEFAULT_TERMS = [
    ("2026-1", "2026-01-05", "2026-04-02", 15000, ["2026-01-01", "2026-02-01", "2026-03-01"]),
    ("2026-2", "2026-04-27", "2026-07-31", 15000, ["2026-05-01", "2026-06-01", "2026-07-01"]),
    ("2026-3", "2026-08-31", "2026-10-23", 15000, ["2026-09-01", "2026-10-01"]),
    ("2027-1", "2027-01-04", "2027-04-01", 15000, ["2027-01-01", "2027-02-01", "2027-03-01"]),
    ("2027-2", "2027-04-26", "2027-07-30", 15000, ["2027-05-01", "2027-06-01", "2027-07-01"]),
    ("2027-3", "2027-08-30", "2027-10-29", 15000, ["2027-09-01", "2027-10-01"]),
]


class Term(db.Model):
    """One school term and its both-ways fee, paid in 1 to 3 instalments."""

    __tablename__ = "terms"
    __table_args__ = (
        CheckConstraint("number BETWEEN 1 AND 3", name="term_number"),
        CheckConstraint("closes > opens", name="closes_after_opens"),
        CheckConstraint(
            "fee BETWEEN 1000 AND 200000 AND mod(fee, 2) = 0", name="fee_in_range_and_even"
        ),
        CheckConstraint("cardinality(due_dates) BETWEEN 1 AND 3", name="one_to_three_instalments"),
    )

    id: Mapped[str] = mapped_column(String(7), primary_key=True)
    year: Mapped[int] = mapped_column(Integer)
    number: Mapped[int] = mapped_column(Integer)
    opens: Mapped[date] = mapped_column(Date, index=True)
    closes: Mapped[date] = mapped_column(Date)
    fee: Mapped[int] = mapped_column(Integer)
    due_dates: Mapped[list[date]] = mapped_column(ARRAY(Date))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @property
    def name(self):
        return f"Term {self.number} · {self.year}"

    def status(self, today):
        """`termStatus` in lib/fees.js."""
        if today < self.opens:
            return "upcoming"
        if today > self.closes:
            return "closed"
        return "current"

    def overlaps(self, opens, closes):
        return opens <= self.closes and self.opens <= closes


def current_term(today):
    """The term open today; in a holiday, the next one to open; after the
    last term, the last one (decided 11 Dec 2026)."""
    terms = db.select(Term)
    return (
        db.session.scalar(terms.where(Term.opens <= today, Term.closes >= today))
        or db.session.scalar(terms.where(Term.opens > today).order_by(Term.opens).limit(1))
        or db.session.scalar(terms.order_by(Term.opens.desc()).limit(1))
    )


def overlapping_term(opens, closes, except_id=None):
    """The first other term that shares a day with opens–closes, or None."""
    query = db.select(Term).where(Term.opens <= closes, Term.closes >= opens)
    if except_id:
        query = query.where(Term.id != except_id)
    return db.session.scalar(query.order_by(Term.opens).limit(1))


def add_default_terms():
    """DEFAULT_TERMS, for the tests (the migration adds them itself)."""
    for term_id, opens, closes, fee, dues in DEFAULT_TERMS:
        year, number = term_id.split("-")
        db.session.add(
            Term(
                id=term_id,
                year=int(year),
                number=int(number),
                opens=date.fromisoformat(opens),
                closes=date.fromisoformat(closes),
                fee=fee,
                due_dates=[date.fromisoformat(d) for d in dues],
            )
        )
    db.session.commit()
