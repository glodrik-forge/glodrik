# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vault credentials: Ansible Vault passwords for templates and test runs (docs: design/vault.md).

Revision ID: 5b8d1f3a7c42
Revises: 9c4e7a2b6d31
"""

import sqlalchemy as sa
from alembic import op

revision = "5b8d1f3a7c42"
down_revision = "9c4e7a2b6d31"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "template_vault_credentials",
        sa.Column("template_id", sa.Uuid(), sa.ForeignKey("templates.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "credential_id",
            sa.Uuid(),
            sa.ForeignKey("credentials.id", ondelete="RESTRICT"),
            primary_key=True,
            index=True,
        ),
    )


def downgrade() -> None:
    op.drop_table("template_vault_credentials")
    op.execute("DELETE FROM credentials WHERE kind = 'vault'")
