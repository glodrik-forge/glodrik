# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik's management EE as a built-in execution environment

Revision ID: 3f9b1d6c4e82
Revises: 8c4d2e9b6a17
"""

import sqlalchemy as sa
from alembic import op

revision = "3f9b1d6c4e82"
down_revision = "8c4d2e9b6a17"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "execution_environments", sa.Column("built_in", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade() -> None:
    op.drop_column("execution_environments", "built_in")
