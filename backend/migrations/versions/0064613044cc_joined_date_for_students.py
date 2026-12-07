"""Joined date for students: the first time the office put them on a route.
Students already on a route joined when they were accepted.

An accepted child without one waits on the New applications card (Part 4).

Revision ID: 0064613044cc
Revises: b96fbe91a01a
Create Date: 2026-12-06 23:49:09.884133

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0064613044cc'
down_revision = 'b96fbe91a01a'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("students", sa.Column("joined_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE students SET joined_at = decided_at WHERE stage = 'on-route'")
    op.create_check_constraint(
        "on_route_has_joined", "students", "stage <> 'on-route' OR joined_at IS NOT NULL"
    )
    op.create_check_constraint(
        "joined_only_when_accepted",
        "students",
        "joined_at IS NULL OR stage IN ('needs-route', 'on-route')",
    )


def downgrade():
    op.drop_constraint("joined_only_when_accepted", "students", type_="check")
    op.drop_constraint("on_route_has_joined", "students", type_="check")
    op.drop_column("students", "joined_at")
