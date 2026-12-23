# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Templates without an inventory (the launch chooses one), machine credential secrets asked at launch (the job keeps
them until it ends), inventory sources' branch, limit and verbosity

Revision ID: 5c1e9a7b3d24
Revises: 2b6e8d4f1a93
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "5c1e9a7b3d24"
down_revision = "2b6e8d4f1a93"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("templates", "inventory_id", nullable=True)
    op.add_column(
        "credentials",
        sa.Column("ask_at_launch", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
    )
    op.add_column("jobs", sa.Column("asked_secrets", sa.LargeBinary(), nullable=True))
    op.add_column("inventory_sources", sa.Column("branch", sa.String(255), nullable=True))
    op.add_column("inventory_sources", sa.Column("limit", sa.Text(), server_default="", nullable=False))
    op.add_column("inventory_sources", sa.Column("verbosity", sa.Integer(), server_default="0", nullable=False))


def downgrade() -> None:
    op.drop_column("inventory_sources", "verbosity")
    op.drop_column("inventory_sources", "limit")
    op.drop_column("inventory_sources", "branch")
    op.drop_column("jobs", "asked_secrets")
    op.drop_column("credentials", "ask_at_launch")
    op.execute("DELETE FROM templates WHERE inventory_id IS NULL")
    op.alter_column("templates", "inventory_id", nullable=False)
