# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""External runs: Ansible runs on other machines, reported by the glodrik.report collection's callback plugin
with a team's reporting token (docs: design/external-runs.md).

Revision ID: 3f7a2c9e5b14
Revises: 8b3e5d1f7c29
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "3f7a2c9e5b14"
down_revision = "8b3e5d1f7c29"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "report_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("team_id", sa.Uuid(), sa.ForeignKey("teams.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(127), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_by", sa.String(63)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("team_id", "name"),
    )
    op.add_column("jobs", sa.Column("external", postgresql.JSONB()))
    op.add_column(
        "jobs", sa.Column("report_token_id", sa.Uuid(), sa.ForeignKey("report_tokens.id", ondelete="SET NULL"))
    )
    op.add_column("jobs", sa.Column("reported_at", sa.DateTime(timezone=True)))
    op.create_index(
        "ix_jobs_external_running",
        "jobs",
        ["reported_at"],
        postgresql_where=sa.text("kind = 'external' AND status = 'running'"),
    )


def downgrade() -> None:
    op.drop_index("ix_jobs_external_running", table_name="jobs")
    op.drop_column("jobs", "reported_at")
    op.drop_column("jobs", "report_token_id")
    op.drop_column("jobs", "external")
    op.drop_table("report_tokens")
