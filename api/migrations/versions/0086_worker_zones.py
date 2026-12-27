# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Worker zones: workers in a network of their own, and the zone of hosts, groups, inventories, sources and jobs

Revision ID: 9a4c2e7f1b35
Revises: 3e8b1f5a9c47
"""

import sqlalchemy as sa
from alembic import op

revision = "9a4c2e7f1b35"
down_revision = "3e8b1f5a9c47"
branch_labels = None
depends_on = None

COLUMNS = {
    "workers": ("zone_id",),
    "inventories": ("zone_id",),
    "hosts": ("zone_id",),
    "groups": ("zone_id",),
    "host_sources": ("zone_id",),
    "group_sources": ("zone_id",),
    "inventory_sources": ("zone_id", "all_zone_id"),
    "library_remote_sources": ("zone_id",),
}


def upgrade() -> None:
    op.create_table(
        "zones",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(63), nullable=False, unique=True),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    for table, columns in COLUMNS.items():
        for column in columns:
            op.add_column(
                table, sa.Column(column, sa.Uuid(), sa.ForeignKey("zones.id", ondelete="RESTRICT"), nullable=True)
            )
            op.create_index(f"ix_{table}_{column}", table, [column])
    op.add_column(
        "jobs", sa.Column("zone_id", sa.Uuid(), sa.ForeignKey("zones.id", ondelete="SET NULL"), nullable=True)
    )
    op.create_index("ix_jobs_zone_id", "jobs", ["zone_id"])


def downgrade() -> None:
    op.drop_index("ix_jobs_zone_id", "jobs")
    op.drop_column("jobs", "zone_id")
    for table, columns in COLUMNS.items():
        for column in columns:
            op.drop_index(f"ix_{table}_{column}", table)
            op.drop_column(table, column)
    op.drop_table("zones")
