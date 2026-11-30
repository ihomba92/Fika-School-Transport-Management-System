"""trip times, with the school's four starting ones

Revision ID: a3547aa867e2
Revises: 2b06f4b23658
Create Date: 2026-11-30 21:52:09.792317

"""
from datetime import time

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'a3547aa867e2'
down_revision = '2b06f4b23658'
branch_labels = None
depends_on = None

GRADES = ('PP1', 'PP2', 'Grade 1', 'Grade 2', 'Grade 3', 'Grade 4',
          'Grade 5', 'Grade 6', 'Grade 7', 'Grade 8', 'Grade 9')

# Two enum types. Created once here (create_type=False on the columns),
# because `grade` is used by two columns and later by the students table.
grade = postgresql.ENUM(*GRADES, name='grade', create_type=False)
trip_run = postgresql.ENUM('morning', 'evening', name='trip_run', create_type=False)

# A copy, not an import of app.models: a migration must keep working after
# the model changes.
STARTING_TRIP_TIMES = [
    ('trip-senior-pickup', 'Senior pickup', 'morning', time(6, 0), 'Grade 4', 'Grade 9'),
    ('trip-junior-pickup', 'Junior pickup', 'morning', time(8, 0), 'PP1', 'Grade 3'),
    ('trip-junior-dropoff', 'Junior drop-off', 'evening', time(14, 0), 'PP1', 'Grade 3'),
    ('trip-senior-dropoff', 'Senior drop-off', 'evening', time(15, 45), 'Grade 4', 'Grade 9'),
]


def upgrade():
    bind = op.get_bind()
    grade.create(bind, checkfirst=True)
    trip_run.create(bind, checkfirst=True)

    trip_times = op.create_table(
        'trip_times',
        sa.Column('id', sa.String(length=40), nullable=False),
        sa.Column('name', sa.String(length=40), nullable=False),
        sa.Column('run', trip_run, nullable=False),
        sa.Column('starts_at', sa.Time(), nullable=False),
        sa.Column('first_grade', grade, nullable=False),
        sa.Column('last_grade', grade, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('removed_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint('char_length(name) BETWEEN 1 AND 40', name='name_length'),
        sa.PrimaryKeyConstraint('id'),
    )

    op.bulk_insert(trip_times, [
        {'id': id_, 'name': name, 'run': run, 'starts_at': starts_at,
         'first_grade': first, 'last_grade': last}
        for id_, name, run, starts_at, first, last in STARTING_TRIP_TIMES
    ])


def downgrade():
    op.drop_table('trip_times')
    bind = op.get_bind()
    trip_run.drop(bind, checkfirst=True)
    grade.drop(bind, checkfirst=True)
