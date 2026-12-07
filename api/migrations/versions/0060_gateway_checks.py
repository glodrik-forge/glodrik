# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The workers' latest check of each gateway

Revision ID: 5d2a8c71e9f4
Revises: 3f9b1d6c4e82
"""

import sqlalchemy as sa
from alembic import op

revision = "5d2a8c71e9f4"
down_revision = "3f9b1d6c4e82"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "gateway_checks",
        sa.Column("worker_id", sa.Uuid(), sa.ForeignKey("workers.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("gateway_id", sa.Uuid(), sa.ForeignKey("gateways.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("error", sa.String(length=255), nullable=True),
        sa.Column("seconds", sa.Float(), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(op.f("ix_gateway_checks_gateway_id"), "gateway_checks", ["gateway_id"])


def downgrade() -> None:
    op.drop_table("gateway_checks")
