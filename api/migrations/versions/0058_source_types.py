# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Inventory sources without a project: NetBox, Foreman / Red Hat Satellite, Amazon EC2, Checkmk

Revision ID: 8c4d2e9b6a17
Revises: 5e1a7c3d8f20
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "8c4d2e9b6a17"
down_revision = "5e1a7c3d8f20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inventory_sources", sa.Column("kind", sa.String(20), nullable=False, server_default="project"))
    op.add_column("inventory_sources", sa.Column("options", JSONB(), nullable=False, server_default="{}"))
    op.alter_column("inventory_sources", "project_id", nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM inventory_sources WHERE project_id IS NULL")
    op.alter_column("inventory_sources", "project_id", nullable=False)
    op.drop_column("inventory_sources", "options")
    op.drop_column("inventory_sources", "kind")
