# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The fact cache: hosts' facts and what jobs changed in them, and the templates' switch for it

Revision ID: 8d3f6a1c9e57
Revises: 5c1e9a7b3d24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "8d3f6a1c9e57"
down_revision = "5c1e9a7b3d24"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("templates", sa.Column("fact_cache", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column("jobs", sa.Column("fact_cache", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_table(
        "host_facts",
        sa.Column("host_id", sa.Uuid(), sa.ForeignKey("hosts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("facts", postgresql.JSONB(), nullable=False),
        sa.Column("gathered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_host_facts_job_id", "host_facts", ["job_id"])
    op.create_table(
        "host_fact_changes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("host_id", sa.Uuid(), sa.ForeignKey("hosts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("changes", postgresql.JSONB(), nullable=False),
    )
    op.create_index("ix_host_fact_changes_job_id", "host_fact_changes", ["job_id"])
    op.create_index("ix_host_fact_changes_host_time", "host_fact_changes", ["host_id", "time"])


def downgrade() -> None:
    op.drop_table("host_fact_changes")
    op.drop_table("host_facts")
    op.drop_column("jobs", "fact_cache")
    op.drop_column("templates", "fact_cache")
