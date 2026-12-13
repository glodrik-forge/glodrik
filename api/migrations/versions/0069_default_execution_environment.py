# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A default execution environment per organization and team; a template's own is optional

Revision ID: 5a9c4e7d2b16
Revises: 2d8f5b1c6e93
"""

import sqlalchemy as sa
from alembic import op

revision = "5a9c4e7d2b16"
down_revision = "2d8f5b1c6e93"
branch_labels = None
depends_on = None

COLUMN = "default_execution_environment_id"


def upgrade() -> None:
    for table in ("organizations", "teams"):
        op.add_column(table, sa.Column(COLUMN, sa.Uuid()))
        op.create_index(f"ix_{table}_{COLUMN}", table, [COLUMN])
        op.create_foreign_key(
            f"{table}_{COLUMN}_fkey", table, "execution_environments", [COLUMN], ["id"], ondelete="RESTRICT"
        )
    op.alter_column("templates", "execution_environment_id", nullable=True)


def downgrade() -> None:
    op.execute(
        f"UPDATE templates t SET execution_environment_id = coalesce(tm.{COLUMN}, o.{COLUMN}, "
        "(SELECT e.id FROM execution_environments e WHERE e.organization_id = o.id AND e.built_in LIMIT 1)) "
        "FROM teams tm JOIN organizations o ON o.id = tm.organization_id "
        "WHERE tm.id = t.team_id AND t.execution_environment_id IS NULL"
    )
    op.alter_column("templates", "execution_environment_id", nullable=False)
    for table in ("teams", "organizations"):
        op.drop_column(table, COLUMN)
