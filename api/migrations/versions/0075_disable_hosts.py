# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Disabled hosts: by hand, and by a source's enabled variable

Revision ID: 3b9d4e61f0a7
Revises: 7e71c652ea2b
"""

import sqlalchemy as sa
from alembic import op

revision = "3b9d4e61f0a7"
down_revision = "7e71c652ea2b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("hosts", sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("host_sources", sa.Column("enabled", sa.Boolean(), nullable=True))
    for name in ("enabled_var", "enabled_value"):
        op.add_column("inventory_sources", sa.Column(name, sa.String(255), nullable=False, server_default=""))


def downgrade() -> None:
    for name in ("enabled_var", "enabled_value"):
        op.drop_column("inventory_sources", name)
    op.drop_column("host_sources", "enabled")
    op.drop_column("hosts", "enabled")
