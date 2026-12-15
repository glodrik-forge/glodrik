# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a running job's worker does before the job's output starts

Revision ID: 7b2e9c4d1f60
Revises: 4e1d7a9b3c58
"""

import sqlalchemy as sa
from alembic import op

revision = "7b2e9c4d1f60"
down_revision = "4e1d7a9b3c58"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("step", sa.String(500), nullable=True))
    op.add_column("jobs", sa.Column("step_started_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "step_started_at")
    op.drop_column("jobs", "step")
