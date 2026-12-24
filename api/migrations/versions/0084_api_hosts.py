# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""API hosts and their versions, for Glodrik's level during rolling updates

Revision ID: 7d2f4b9c1e63
Revises: 5c1a8e3d7b20
"""

import sqlalchemy as sa
from alembic import op

revision = "7d2f4b9c1e63"
down_revision = "5c1a8e3d7b20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "api_hosts",
        sa.Column("name", sa.String(127), primary_key=True),
        sa.Column("version", sa.String(63), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("api_hosts")
