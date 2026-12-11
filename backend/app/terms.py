"""The current term for the screens (FR-6). Terms are kept in the `terms`
table since Module 7 (decided 11 Dec 2026); this module turns the current
one into the contract's Term."""

from app.models import current_term as current_term_row
from app.payments.fees import NOT_BILLED, term_json


def current_term(today):
    """The term open today; in a holiday, the next to open; after the last
    term, the last one. None only when there are no terms."""
    term = current_term_row(today)
    return term_json(term) if term else None


def not_billed():
    """A child who isn't billed this term."""
    return dict(NOT_BILLED)
