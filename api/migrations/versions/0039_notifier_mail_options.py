# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notifiers: the time zone of their mails' times, and whether failed tasks' output goes in them.

Revision ID: 4c8e1a7d2f05
Revises: 9e4b2c6a8d13
"""

import sqlalchemy as sa
from alembic import op

revision = "4c8e1a7d2f05"
down_revision = "9e4b2c6a8d13"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("notifiers", sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"))
    op.add_column("notifiers", sa.Column("include_output", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    op.drop_column("notifiers", "include_output")
    op.drop_column("notifiers", "timezone")
