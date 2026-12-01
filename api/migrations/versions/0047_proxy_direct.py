# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Projects may connect directly, not through the proxy the worker host passes into containers (docs:
design/projects.md). Existing projects keep the worker's settings.

Revision ID: 4d8b2f6a9c35
Revises: 7a3c5e9b1d24
"""

import sqlalchemy as sa
from alembic import op

revision = "4d8b2f6a9c35"
down_revision = "7a3c5e9b1d24"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("proxy_direct", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("projects", "proxy_direct", server_default=None)


def downgrade() -> None:
    op.drop_column("projects", "proxy_direct")
