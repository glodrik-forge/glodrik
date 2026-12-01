# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""when dispatch last started finding no eligible worker for a pending job

Revision ID: 3f6b9d2e8a47
Revises: 7c4e2a8f1d95

Docs: design/workers.md (no eligible worker). Jobs without a worker for GLODRIK_NO_WORKER_TIMEOUT_SECONDS end
with an error.
"""

from alembic import op
import sqlalchemy as sa


revision = '3f6b9d2e8a47'
down_revision = '7c4e2a8f1d95'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('jobs', sa.Column('no_worker_since', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('jobs', 'no_worker_since')
