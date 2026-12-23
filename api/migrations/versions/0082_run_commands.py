# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run commands: templates that come with Glodrik (one per team) and the organizations' built-in projects

Revision ID: 3b7e2d9f4a18
Revises: 8d3f6a1c9e57
"""

import sqlalchemy as sa
from alembic import op

revision = "3b7e2d9f4a18"
down_revision = "8d3f6a1c9e57"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("templates", sa.Column("built_in", sa.String(20), nullable=True))
    op.create_index(
        "ix_templates_built_in",
        "templates",
        ["team_id", "built_in"],
        unique=True,
        postgresql_where=sa.text("built_in IS NOT NULL"),
    )
    op.create_index(
        "ix_projects_built_in",
        "projects",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'built_in'"),
    )


def downgrade() -> None:
    op.execute("DELETE FROM templates WHERE built_in IS NOT NULL")
    op.execute("DELETE FROM projects WHERE kind = 'built_in'")
    op.drop_index("ix_projects_built_in", table_name="projects")
    op.drop_index("ix_templates_built_in", table_name="templates")
    op.drop_column("templates", "built_in")
