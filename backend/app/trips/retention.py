"""How long bus positions are kept (Module 6, decided 10 Dec 2026): 90 days.
`pipenv run prune` runs it; the index on recorded_at keeps it quick."""

from datetime import timedelta

from app.clock import now
from app.extensions import db
from app.models import TripPosition

KEEP_DAYS = 90


def prune_positions(days=KEEP_DAYS):
    """Deletes positions recorded more than `days` ago; answers how many."""
    cutoff = now() - timedelta(days=days)
    removed = db.session.execute(
        db.delete(TripPosition).where(TripPosition.recorded_at < cutoff)
    ).rowcount
    db.session.commit()
    return removed
