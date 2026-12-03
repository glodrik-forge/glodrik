# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""a machine credential per template, and default machine credentials of teams and organizations

Revision ID: 5a1d7e3c9b62
Revises: 3f6b9d2e8a47

Docs: design/credentials-and-jump-hosts.md (which credential a host gets): host, its groups, the template, the
team's default, the organization's default.
"""

from alembic import op
import sqlalchemy as sa


revision = "5a1d7e3c9b62"
down_revision = "3f6b9d2e8a47"
branch_labels = None
depends_on = None

TABLES = (
    ("templates", "credential_id"),
    ("teams", "default_credential_id"),
    ("organizations", "default_credential_id"),
)


def upgrade() -> None:
    for table, column in TABLES:
        op.add_column(table, sa.Column(column, sa.Uuid(), nullable=True))
        op.create_foreign_key(f"{table}_{column}_fkey", table, "credentials", [column], ["id"], ondelete="RESTRICT")
        op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade() -> None:
    for table, column in TABLES:
        op.drop_index(f"ix_{table}_{column}", table)
        op.drop_constraint(f"{table}_{column}_fkey", table, type_="foreignkey")
        op.drop_column(table, column)
