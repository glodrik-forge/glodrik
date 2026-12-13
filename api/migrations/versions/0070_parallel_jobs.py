# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Workers run several jobs at a time; templates may allow simultaneous jobs

Revision ID: 8c3f6b2e9a47
Revises: 5a9c4e7d2b16
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB as Json

revision = "8c3f6b2e9a47"
down_revision = "5a9c4e7d2b16"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workers", sa.Column("parallel_jobs", sa.Integer(), nullable=True))
    op.add_column("workers", sa.Column("capacity", Json(), nullable=True))
    op.add_column("templates", sa.Column("allow_simultaneous", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("templates", "allow_simultaneous")
    op.drop_column("workers", "capacity")
    op.drop_column("workers", "parallel_jobs")
