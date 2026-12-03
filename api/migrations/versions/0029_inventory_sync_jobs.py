# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""inventory sync jobs: their source and what they changed

Revision ID: 2b7d4f9a6c13
Revises: 9d2f5b7e3a61

Docs: design/inventory-sources.md, "Sync is a job".
"""

from alembic import op
import sqlalchemy as sa


revision = "2b7d4f9a6c13"
down_revision = "9d2f5b7e3a61"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column(
            "inventory_source_id", sa.Uuid(), sa.ForeignKey("inventory_sources.id", ondelete="SET NULL"), nullable=True
        ),
    )
    op.add_column("jobs", sa.Column("inventory_changes", sa.dialects.postgresql.JSONB(), nullable=True))
    op.create_index("ix_jobs_inventory_source_id", "jobs", ["inventory_source_id"])


def downgrade() -> None:
    op.execute(
        "UPDATE inventory_sources SET sync_job_id = NULL WHERE sync_job_id IN "
        "(SELECT id FROM jobs WHERE kind = 'inventory_sync')"
    )
    op.execute("DELETE FROM jobs WHERE kind = 'inventory_sync'")
    op.drop_index("ix_jobs_inventory_source_id", "jobs")
    op.drop_column("jobs", "inventory_changes")
    op.drop_column("jobs", "inventory_source_id")
