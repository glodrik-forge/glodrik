# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Projects may skip git's TLS certificate check (docs: design/projects.md), off for all existing ones.

Revision ID: 7a3c5e9b1d24
Revises: 2e6f9a4c8b13
"""

import sqlalchemy as sa
from alembic import op

revision = "7a3c5e9b1d24"
down_revision = "2e6f9a4c8b13"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("skip_tls_verify", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("projects", "skip_tls_verify", server_default=None)


def downgrade() -> None:
    op.drop_column("projects", "skip_tls_verify")
