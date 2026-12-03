# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""automation content per sync, descriptions

Revision ID: 2b6e8f4a9c17
Revises: 5d8a2c7e1b94

A successful sync keeps what its commit offers (playbooks with the first play's name, roles,
collections; the worker's catalog.py), and the project that of its last sync. Projects and templates
get a description. See docs: design/projects.md, "What a sync shows: automation content".
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "2b6e8f4a9c17"
down_revision = "5d8a2c7e1b94"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("project_catalog", postgresql.JSONB(), nullable=True))
    op.add_column("projects", sa.Column("catalog", postgresql.JSONB(), nullable=True))
    for table in ("projects", "templates"):
        op.add_column(table, sa.Column("description", sa.Text(), nullable=False, server_default=""))
        op.alter_column(table, "description", server_default=None)


def downgrade() -> None:
    op.drop_column("templates", "description")
    op.drop_column("projects", "description")
    op.drop_column("projects", "catalog")
    op.drop_column("jobs", "project_catalog")
