# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""cancelling jobs

Revision ID: 4a7c1e9b2d63
Revises: 8f2d5b1c6e40

A running job's cancel is requested (when, by whom) and confirmed by its worker; waiting and pending
jobs are canceled at once. See docs: design/jobs-and-insights.md, "Cancelling jobs".
"""

from alembic import op
import sqlalchemy as sa


revision = '4a7c1e9b2d63'
down_revision = '8f2d5b1c6e40'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('jobs', sa.Column('cancel_requested_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('jobs', sa.Column('canceled_by', sa.String(length=150), nullable=True))


def downgrade() -> None:
    op.drop_column('jobs', 'canceled_by')
    op.drop_column('jobs', 'cancel_requested_at')
