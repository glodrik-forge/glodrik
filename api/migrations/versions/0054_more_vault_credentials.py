# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vault credentials for inventory sources, and a team's and an organization's default vault credentials
(docs: design/vault.md).

Revision ID: 7e2a9c4d1b58
Revises: 3f7b2d9c4e18
"""

import sqlalchemy as sa
from alembic import op

revision = "7e2a9c4d1b58"
down_revision = "3f7b2d9c4e18"
branch_labels = None
depends_on = None

TABLES = (
    ("inventory_source_vault_credentials", "source_id", "inventory_sources"),
    ("team_vault_credentials", "team_id", "teams"),
    ("organization_vault_credentials", "organization_id", "organizations"),
)


def upgrade() -> None:
    for table, column, owner in TABLES:
        op.create_table(
            table,
            sa.Column(column, sa.Uuid(), sa.ForeignKey(f"{owner}.id", ondelete="CASCADE"), primary_key=True),
            sa.Column(
                "credential_id",
                sa.Uuid(),
                sa.ForeignKey("credentials.id", ondelete="RESTRICT"),
                primary_key=True,
                index=True,
            ),
        )


def downgrade() -> None:
    for table, _column, _owner in TABLES:
        op.drop_table(table)
