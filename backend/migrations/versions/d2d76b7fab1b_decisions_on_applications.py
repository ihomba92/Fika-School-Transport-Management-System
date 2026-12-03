"""Decisions on applications: only a declined child keeps a reason, and
only an application waiting for the office has no decision date.

Revision ID: d2d76b7fab1b
Revises: ccc7188b457a
Create Date: 2026-12-03 15:12:56.391441

"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'd2d76b7fab1b'
down_revision = 'ccc7188b457a'
branch_labels = None
depends_on = None


def upgrade():
    # Students decided before this check existed: use the day they applied.
    op.execute(
        "UPDATE students SET decided_at = applied_at "
        "WHERE stage <> 'applied' AND decided_at IS NULL"
    )
    op.execute("UPDATE students SET decided_at = NULL WHERE stage = 'applied'")
    op.execute("UPDATE students SET decline_reason = NULL WHERE stage <> 'declined'")
    op.create_check_constraint(
        "reason_only_when_declined", "students", "stage = 'declined' OR decline_reason IS NULL"
    )
    op.create_check_constraint(
        "decided_unless_applied", "students", "(stage = 'applied') = (decided_at IS NULL)"
    )


def downgrade():
    op.drop_constraint("decided_unless_applied", "students", type_="check")
    op.drop_constraint("reason_only_when_declined", "students", type_="check")
