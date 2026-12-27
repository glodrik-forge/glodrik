# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Project archives: a commit's content for workers in zones

Revision ID: 4d7e9a2c6b18
Revises: 9a4c2e7f1b35
"""

import sqlalchemy as sa
from alembic import op

revision = "4d7e9a2c6b18"
down_revision = "9a4c2e7f1b35"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_archives",
        sa.Column("project_id", sa.Uuid(), primary_key=True),
        sa.Column("revision", sa.String(64), primary_key=True),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("project_archives")
