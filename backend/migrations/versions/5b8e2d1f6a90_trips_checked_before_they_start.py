"""A drop-off's boarding check happens before it leaves school (Module 6,
Part 1), so a trip record can exist before Start: started_at may be empty,
and only a started trip counts as the driver's running one.

Revision ID: 5b8e2d1f6a90
Revises: 2296a0294de3
Create Date: 2026-12-10 19:30:00

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '5b8e2d1f6a90'
down_revision = '2296a0294de3'
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column('trips', 'started_at', existing_type=sa.DateTime(timezone=True), nullable=True)
    op.drop_constraint('ends_after_start', 'trips', type_='check')
    op.create_check_constraint(
        'ends_after_start',
        'trips',
        'ended_at IS NULL OR (started_at IS NOT NULL AND ended_at >= started_at)',
    )
    op.drop_index('uq_trips_running_driver', table_name='trips')
    op.create_index(
        'uq_trips_running_driver',
        'trips',
        ['driver_id'],
        unique=True,
        postgresql_where=sa.text('started_at IS NOT NULL AND ended_at IS NULL'),
    )


def downgrade():
    # Trips only checked at boarding never started: they go.
    op.execute('DELETE FROM trips WHERE started_at IS NULL')
    op.drop_index('uq_trips_running_driver', table_name='trips')
    op.create_index(
        'uq_trips_running_driver',
        'trips',
        ['driver_id'],
        unique=True,
        postgresql_where=sa.text('ended_at IS NULL'),
    )
    op.drop_constraint('ends_after_start', 'trips', type_='check')
    op.create_check_constraint('ends_after_start', 'trips', 'ended_at IS NULL OR ended_at >= started_at')
    op.alter_column('trips', 'started_at', existing_type=sa.DateTime(timezone=True), nullable=False)
