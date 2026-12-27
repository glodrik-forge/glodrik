# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Credentials and gateways from inventory sources: glodrik_credential and glodrik_gateway, and a source's defaults

Revision ID: 3e8b1f5a9c47
Revises: 7d2f4b9c1e63
"""

import sqlalchemy as sa
from alembic import op

revision = "3e8b1f5a9c47"
down_revision = "7d2f4b9c1e63"
branch_labels = None
depends_on = None

COLUMNS = {
    "host_sources": ("credential_id", "gateway_id"),
    "group_sources": ("credential_id", "gateway_id"),
    "inventory_sources": ("credential_id", "gateway_id", "all_credential_id", "all_gateway_id"),
}


def upgrade() -> None:
    for table, columns in COLUMNS.items():
        for column in columns:
            target = "credentials.id" if "credential" in column else "gateways.id"
            op.add_column(
                table, sa.Column(column, sa.Uuid(), sa.ForeignKey(target, ondelete="RESTRICT"), nullable=True)
            )
            op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade() -> None:
    for table, columns in COLUMNS.items():
        for column in columns:
            op.drop_index(f"ix_{table}_{column}", table)
            op.drop_column(table, column)
