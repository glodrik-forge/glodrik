# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Workers' Library settings: jobs at a time and versions at once as an admin chose them, and as the worker reports

Revision ID: 5d8e2a7c9f13
Revises: 7a2c5e9d1b40
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB as Json

revision = "5d8e2a7c9f13"
down_revision = "7a2c5e9d1b40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workers", sa.Column("library_jobs", sa.Integer(), nullable=True))
    op.add_column("workers", sa.Column("library_threads", sa.Integer(), nullable=True))
    op.add_column("workers", sa.Column("library", Json(), nullable=True))


def downgrade() -> None:
    op.drop_column("workers", "library")
    op.drop_column("workers", "library_threads")
    op.drop_column("workers", "library_jobs")
