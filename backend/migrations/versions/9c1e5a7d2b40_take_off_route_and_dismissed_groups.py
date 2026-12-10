"""Taking students off a route, and dismissed groups (Modules 4 and 5, Part
3): a student waiting for a route has no route, and the Routes page
remembers the groups the office dismissed.

Revision ID: 9c1e5a7d2b40
Revises: f0777a088078
Create Date: 2026-12-10 12:05:00

"""

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "9c1e5a7d2b40"
down_revision = "f0777a088078"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "dismissed_groups",
        sa.Column("group_id", sa.String(length=2000), nullable=False),
        sa.Column(
            "dismissed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("dismissed_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["dismissed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("group_id"),
    )
    # Anyone not on a route keeps no route: older rows could still have one
    # left from before routes were saved with the stage. Their stops are
    # cleared too, as leave_run would.
    op.execute(
        """
        UPDATE places SET stop_id = NULL
        WHERE student_id IN (SELECT id FROM students WHERE stage <> 'on-route')
        """
    )
    op.execute(
        """
        UPDATE students SET morning_route_id = NULL, evening_route_id = NULL
        WHERE stage <> 'on-route'
        """
    )
    op.create_check_constraint(
        "route_only_when_on_route",
        "students",
        "stage = 'on-route' OR (morning_route_id IS NULL AND evening_route_id IS NULL)",
    )


def downgrade():
    op.drop_constraint("route_only_when_on_route", "students", type_="check")
    op.drop_table("dismissed_groups")
