# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Schedules run for their target's team: owner_id is only who last changed them (changed_by_id)

Revision ID: 4e8b1c7a2f90
Revises: 9c2e7a1d5b38
"""

from alembic import op

revision = "4e8b1c7a2f90"
down_revision = "9c2e7a1d5b38"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("schedules", "owner_id", new_column_name="changed_by_id")
    op.execute("ALTER INDEX ix_schedules_owner_id RENAME TO ix_schedules_changed_by_id")
    op.execute("ALTER TABLE schedules RENAME CONSTRAINT schedules_owner_id_fkey TO schedules_changed_by_id_fkey")


def downgrade() -> None:
    op.execute("ALTER TABLE schedules RENAME CONSTRAINT schedules_changed_by_id_fkey TO schedules_owner_id_fkey")
    op.execute("ALTER INDEX ix_schedules_changed_by_id RENAME TO ix_schedules_owner_id")
    op.alter_column("schedules", "changed_by_id", new_column_name="owner_id")
