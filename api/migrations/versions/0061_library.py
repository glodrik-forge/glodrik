# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library (docs: design/library.md): namespaces owned by an organization or a team, their collections and
collection versions, remote sources to sync from, and the jobs that import and sync. Grants can apply to a
namespace. Every organization gets the Library first in its Galaxy servers ("library" in galaxy_credential_ids).

Revision ID: 7a2c5e9d1b40
Revises: 5d2a8c71e9f4
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB as Json

revision = "7a2c5e9d1b40"
down_revision = "5d2a8c71e9f4"
branch_labels = None
depends_on = None

SCOPES_BEFORE = ("team", "folder", "template", "credential", "gateway", "inventory", "project", "execution_environment")
SCOPES = (*SCOPES_BEFORE, "namespace")


def _grant_constraints(scopes) -> None:
    cols = ", ".join(f"{x}_id" for x in scopes)
    op.execute(f"ALTER TABLE grants ADD CONSTRAINT grants_one_scope CHECK (num_nonnulls({cols}) <= 1)")
    op.execute(
        "ALTER TABLE grants ADD CONSTRAINT grants_principal_scope_key UNIQUE NULLS NOT DISTINCT "
        f"(user_id, group_id, grantee_team_id, organization_id, {cols})"
    )


def _now():
    return sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "library_namespaces",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("team_id", sa.Uuid(), sa.ForeignKey("teams.id", ondelete="RESTRICT"), nullable=True, index=True),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("links", Json(), nullable=False),
        sa.Column("synced", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.UniqueConstraint("organization_id", "name"),
    )
    op.create_table(
        "library_collections",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "namespace_id",
            sa.Uuid(),
            sa.ForeignKey("library_namespaces.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("deprecated", sa.Boolean(), nullable=False),
        sa.Column("latest_version", sa.String(128), nullable=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("tags", Json(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.UniqueConstraint("namespace_id", "name"),
    )
    op.create_table(
        "library_remote_sources",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("team_id", sa.Uuid(), sa.ForeignKey("teams.id", ondelete="RESTRICT"), nullable=True, index=True),
        sa.Column("name", sa.String(127), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        *(
            sa.Column(c, sa.Uuid(), sa.ForeignKey("credentials.id", ondelete="RESTRICT"), nullable=True, index=True)
            for c in ("credential_id", "proxy_credential_id", "ca_credential_id")
        ),
        sa.Column("skip_tls_verify", sa.Boolean(), nullable=False),
        sa.Column("proxy_direct", sa.Boolean(), nullable=False),
        sa.Column("collections", Json(), nullable=False),
        sa.Column("version_regex", sa.String(255), nullable=True),
        sa.Column("latest_count", sa.Integer(), nullable=True),
        sa.Column("ansible_version", sa.String(32), nullable=True),
        sa.Column("prereleases", sa.Boolean(), nullable=False),
        sa.Column("dependencies", sa.Boolean(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column(
            "sync_job_id",
            sa.Uuid(),
            sa.ForeignKey("jobs.id", ondelete="SET NULL", name="fk_library_remote_sources_sync_job_id"),
            nullable=True,
        ),
        sa.Column("sync_status", sa.String(20), nullable=True),
        sa.Column("sync_error", sa.Text(), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.UniqueConstraint("organization_id", "team_id", "name", postgresql_nulls_not_distinct=True),
    )
    op.create_table(
        "library_collection_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "collection_id",
            sa.Uuid(),
            sa.ForeignKey("library_collections.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("version", sa.String(128), nullable=False),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False, index=True),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("manifest", Json(), nullable=False),
        sa.Column("requires_ansible", sa.String(255), nullable=True),
        sa.Column("dependencies", Json(), nullable=False),
        sa.Column("readme", sa.Text(), nullable=False),
        sa.Column("contents", Json(), nullable=False),
        sa.Column("docs", Json(), nullable=False),
        sa.Column("import_job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("import_error", sa.Text(), nullable=True),
        sa.Column(
            "published_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
        ),
        sa.Column("published_by", sa.String(127), nullable=True),
        sa.Column(
            "remote_source_id",
            sa.Uuid(),
            sa.ForeignKey("library_remote_sources.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("remote_source_name", sa.String(127), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("collection_id", "version"),
    )
    for column, table in (
        ("library_namespace_id", "library_namespaces"),
        ("library_remote_source_id", "library_remote_sources"),
    ):
        op.add_column("jobs", sa.Column(column, sa.Uuid(), nullable=True))
        op.create_foreign_key(f"jobs_{column}_fkey", "jobs", table, [column], ["id"], ondelete="SET NULL")
        op.create_index(f"ix_jobs_{column}", "jobs", [column])
    op.add_column("jobs", sa.Column("library_result", Json(), nullable=True))
    op.execute(
        "UPDATE organizations SET galaxy_credential_ids = '[\"library\"]'::jsonb || galaxy_credential_ids "
        "WHERE NOT galaxy_credential_ids @> '[\"library\"]'::jsonb"
    )
    op.add_column("grants", sa.Column("namespace_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "grants_namespace_id_fkey", "grants", "library_namespaces", ["namespace_id"], ["id"], ondelete="CASCADE"
    )
    op.create_index("ix_grants_namespace_id", "grants", ["namespace_id"])
    op.execute("ALTER TABLE grants DROP CONSTRAINT grants_one_scope")
    op.execute("ALTER TABLE grants DROP CONSTRAINT grants_principal_scope_key")
    _grant_constraints(SCOPES)


def downgrade() -> None:
    op.execute("UPDATE organizations SET galaxy_credential_ids = galaxy_credential_ids - 'library'")
    op.execute("DELETE FROM jobs WHERE kind IN ('library_import', 'library_sync')")
    for column in ("library_namespace_id", "library_remote_source_id", "library_result"):
        op.drop_column("jobs", column)
    op.execute("DELETE FROM grants WHERE namespace_id IS NOT NULL")
    op.execute("ALTER TABLE grants DROP CONSTRAINT grants_one_scope")
    op.execute("ALTER TABLE grants DROP CONSTRAINT grants_principal_scope_key")
    op.drop_column("grants", "namespace_id")
    _grant_constraints(SCOPES_BEFORE)
    op.drop_table("library_collection_versions")
    op.drop_table("library_remote_sources")
    op.drop_table("library_collections")
    op.drop_table("library_namespaces")
