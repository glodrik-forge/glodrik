# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""schedules

Revision ID: 7a3d1f5e9b62
Revises: 5c1e9a7d2f40

Docs: design/schedules.md.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "7a3d1f5e9b62"
down_revision = "5c1e9a7d2f40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "schedules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(127), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("template_id", sa.Uuid(), sa.ForeignKey("templates.id", ondelete="CASCADE"), nullable=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=True),
        sa.Column(
            "inventory_source_id", sa.Uuid(), sa.ForeignKey("inventory_sources.id", ondelete="CASCADE"), nullable=True
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("timezone", sa.String(63), nullable=False),
        sa.Column("rule", postgresql.JSONB(), nullable=False),
        sa.Column("overlap", sa.String(10), nullable=False, server_default="skip"),
        sa.Column("limit", sa.Text(), nullable=True),
        sa.Column("extra_vars", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("survey", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("secret_vars", sa.LargeBinary(), nullable=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "(template_id IS NOT NULL)::int + (project_id IS NOT NULL)::int"
            " + (inventory_source_id IS NOT NULL)::int = 1",
            name="schedules_one_target",
        ),
    )
    for col in (
        "organization_id",
        "template_id",
        "project_id",
        "inventory_source_id",
        "owner_id",
        "next_run_at",
        "last_job_id",
    ):
        op.create_index(f"ix_schedules_{col}", "schedules", [col])
    op.add_column(
        "jobs", sa.Column("schedule_id", sa.Uuid(), sa.ForeignKey("schedules.id", ondelete="SET NULL"), nullable=True)
    )
    op.add_column("jobs", sa.Column("schedule_name", sa.String(127), nullable=True))
    op.create_index("ix_jobs_schedule_id", "jobs", ["schedule_id"])


def downgrade() -> None:
    op.drop_index("ix_jobs_schedule_id", "jobs")
    op.drop_column("jobs", "schedule_name")
    op.drop_column("jobs", "schedule_id")
    op.drop_table("schedules")
