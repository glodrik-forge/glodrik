# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Surveys: templates' switch (on for those that have one), and defaults of password questions, encrypted

Revision ID: 2b6e8d4f1a93
Revises: 7d3f9a2c6e14
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "2b6e8d4f1a93"
down_revision = "7d3f9a2c6e14"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("templates", sa.Column("survey_enabled", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column(
        "templates",
        sa.Column("survey_secret_defaults", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("templates", "survey_secret_defaults")
    op.drop_column("templates", "survey_enabled")
