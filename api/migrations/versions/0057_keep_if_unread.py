# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Inventory sources: keep what a sync doesn't report if it couldn't read some files

Revision ID: 5e1a7c3d8f20
Revises: 2c8d5a1f9e64
"""

import sqlalchemy as sa
from alembic import op

revision = "5e1a7c3d8f20"
down_revision = "2c8d5a1f9e64"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "inventory_sources", sa.Column("keep_if_unread", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade() -> None:
    op.drop_column("inventory_sources", "keep_if_unread")
