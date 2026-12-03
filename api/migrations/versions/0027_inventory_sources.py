# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""inventory sources and their claims on hosts, groups, memberships and nestings

Revision ID: 6c3e1a9d4b28
Revises: 4a9c2e7f1d36

Docs: design/inventory-sources.md. Everything that exists is hand-made (manual); host names get 253
characters (FQDNs) and group names 255.
"""

from alembic import op
import sqlalchemy as sa


revision = "6c3e1a9d4b28"
down_revision = "4a9c2e7f1d36"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "inventory_sources",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "inventory_id", sa.Uuid(), sa.ForeignKey("inventories.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("name", sa.String(63), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False, index=True
        ),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("ee_image", sa.Text(), nullable=True),
        sa.Column(
            "proxy_credential_id",
            sa.Uuid(),
            sa.ForeignKey("credentials.id", ondelete="RESTRICT"),
            nullable=True,
            index=True,
        ),
        sa.Column(
            "ca_credential_id",
            sa.Uuid(),
            sa.ForeignKey("credentials.id", ondelete="RESTRICT"),
            nullable=True,
            index=True,
        ),
        sa.Column("sync_after_project", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("update_on_launch", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("update_cache_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False, server_default="300"),
        sa.Column("all_vars", sa.dialects.postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("revision", sa.String(64), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "sync_job_id",
            sa.Uuid(),
            sa.ForeignKey("jobs.id", ondelete="SET NULL", name="fk_inventory_sources_sync_job_id"),
            nullable=True,
        ),
        sa.Column("sync_status", sa.String(20), nullable=True),
        sa.Column("sync_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("inventory_id", "name"),
    )
    op.create_table(
        "inventory_source_credentials",
        sa.Column("source_id", sa.Uuid(), sa.ForeignKey("inventory_sources.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "credential_id",
            sa.Uuid(),
            sa.ForeignKey("credentials.id", ondelete="RESTRICT"),
            primary_key=True,
            index=True,
        ),
    )
    op.create_table(
        "host_sources",
        sa.Column("host_id", sa.Uuid(), sa.ForeignKey("hosts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "source_id",
            sa.Uuid(),
            sa.ForeignKey("inventory_sources.id", ondelete="CASCADE"),
            primary_key=True,
            index=True,
        ),
        sa.Column("vars", sa.dialects.postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("address", sa.String(253), nullable=True),
        sa.Column("port", sa.Integer(), nullable=True),
    )
    op.create_table(
        "group_sources",
        sa.Column("group_id", sa.Uuid(), sa.ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "source_id",
            sa.Uuid(),
            sa.ForeignKey("inventory_sources.id", ondelete="CASCADE"),
            primary_key=True,
            index=True,
        ),
        sa.Column("vars", sa.dialects.postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("priority", sa.Integer(), nullable=True),
    )
    op.create_table(
        "group_host_sources",
        sa.Column("group_id", sa.Uuid(), sa.ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("host_id", sa.Uuid(), sa.ForeignKey("hosts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "source_id",
            sa.Uuid(),
            sa.ForeignKey("inventory_sources.id", ondelete="CASCADE"),
            primary_key=True,
            index=True,
        ),
    )
    op.create_table(
        "group_child_sources",
        sa.Column("parent_id", sa.Uuid(), sa.ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("child_id", sa.Uuid(), sa.ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "source_id",
            sa.Uuid(),
            sa.ForeignKey("inventory_sources.id", ondelete="CASCADE"),
            primary_key=True,
            index=True,
        ),
    )
    for table in ("hosts", "groups", "group_hosts", "group_children"):
        op.add_column(table, sa.Column("manual", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.alter_column("hosts", "name", type_=sa.String(253))
    op.alter_column("groups", "name", type_=sa.String(255))


def downgrade() -> None:
    # Sourced entries can't be kept without their sources.
    op.execute("DELETE FROM hosts WHERE NOT manual")
    op.execute("DELETE FROM groups WHERE NOT manual")
    op.execute("DELETE FROM group_hosts WHERE NOT manual")
    op.execute("DELETE FROM group_children WHERE NOT manual")
    op.execute("DELETE FROM hosts WHERE length(name) > 63")
    op.execute("DELETE FROM groups WHERE length(name) > 63")
    op.alter_column("groups", "name", type_=sa.String(63))
    op.alter_column("hosts", "name", type_=sa.String(63))
    for table in ("group_children", "group_hosts", "groups", "hosts"):
        op.drop_column(table, "manual")
    for table in (
        "group_child_sources",
        "group_host_sources",
        "group_sources",
        "host_sources",
        "inventory_source_credentials",
        "inventory_sources",
    ):
        op.drop_table(table)
