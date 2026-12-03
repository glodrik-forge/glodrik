# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Execution environments as objects (docs: design/execution-environments.md).

Templates and inventory sources named an image; now they reference an execution environment. Each image in use
becomes an execution environment of its organization (pull "missing": an image a worker has isn't pulled, so
jobs run as before), named after the image. Past jobs keep their image and are linked to it where it matches.
Grants can apply to an execution environment, workers report their images, and registry credentials log in.

Revision ID: 2e6f9a4c8b13
Revises: 5b8d1f3a7c42
"""

import re
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB as Json

revision = "2e6f9a4c8b13"
down_revision = "5b8d1f3a7c42"
branch_labels = None
depends_on = None

SCOPES_BEFORE = ("team", "folder", "template", "credential", "gateway", "inventory", "project")
SCOPES = (*SCOPES_BEFORE, "execution_environment")


def _grant_constraints(scopes) -> None:
    cols = ", ".join(f"{x}_id" for x in scopes)
    op.execute(f"ALTER TABLE grants ADD CONSTRAINT grants_one_scope CHECK (num_nonnulls({cols}) <= 1)")
    op.execute(
        "ALTER TABLE grants ADD CONSTRAINT grants_principal_scope_key UNIQUE NULLS NOT DISTINCT "
        f"(user_id, group_id, organization_id, {cols})"
    )


# stats.templates (migration 0026) keeps its ee_image column, now the execution environment's image.
TEMPLATES_VIEW = """CREATE OR REPLACE VIEW stats.templates AS
SELECT t.id, t.name, t.folder_id, coalesce(f.path, '') AS folder, t.playbook, t.inventory_id, {ee} AS ee_image,
       t.created_at, t.team_id
FROM templates t JOIN teams tm ON tm.id = t.team_id LEFT JOIN stats.folders f ON f.id = t.folder_id{join}
WHERE true"""
NEW_VIEW = TEMPLATES_VIEW.format(
    ee="e.image::text", join="\nJOIN execution_environments e ON e.id = t.execution_environment_id"
)
OLD_VIEW = TEMPLATES_VIEW.format(ee="t.ee_image", join="")


def name_for(image: str, taken: set[str]) -> str:
    """ee-minimal for quay.io/org/ee-minimal:latest, ee-minimal-2.16 for its tag 2.16; unique in taken."""
    ref = image.split("@", 1)[0]
    last = ref.rsplit("/", 1)[-1]
    repo, _, tag = last.partition(":")
    base = repo if tag in ("", "latest") else f"{repo}-{tag}"
    base = re.sub(r"[^A-Za-z0-9_.-]", "-", base).strip("-._")[:56] or "ee"
    if not base[0].isalnum():
        base = "ee-" + base
    name, n = base, 2
    while name.lower() in taken:
        name, n = f"{base}-{n}", n + 1
    taken.add(name.lower())
    return name


def upgrade() -> None:
    op.create_table(
        "execution_environments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False, index=True),
        sa.Column("team_id", sa.Uuid(), sa.ForeignKey("teams.id"), nullable=True, index=True),
        sa.Column("name", sa.String(63), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("image", sa.String(1024), nullable=False),
        sa.Column("pull", sa.String(10), nullable=False, server_default="missing"),
        sa.Column("registry_credential_id", sa.Uuid(), sa.ForeignKey("credentials.id"), nullable=True, index=True),
        sa.Column("inspection", Json(), nullable=True),
        sa.Column("inspection_status", sa.String(10), nullable=True),
        sa.Column("inspection_error", sa.Text(), nullable=True),
        sa.Column("inspection_worker", sa.String(127), nullable=True),
        sa.Column("inspection_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("inspected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("organization_id", "team_id", "name", postgresql_nulls_not_distinct=True),
    )
    # Grants on an execution environment.
    op.add_column("grants", sa.Column("execution_environment_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "grants_execution_environment_id_fkey",
        "grants",
        "execution_environments",
        ["execution_environment_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_grants_execution_environment_id", "grants", ["execution_environment_id"])
    op.execute("ALTER TABLE grants DROP CONSTRAINT grants_one_scope")
    op.execute("ALTER TABLE grants DROP CONSTRAINT grants_principal_scope_key")
    _grant_constraints(SCOPES)

    op.add_column("workers", sa.Column("images", Json(), nullable=False, server_default="[]"))
    for table in ("templates", "inventory_sources", "jobs"):
        op.add_column(table, sa.Column("execution_environment_id", sa.Uuid(), nullable=True))
        op.create_index(f"ix_{table}_execution_environment_id", table, ["execution_environment_id"])

    # Each image in use: an execution environment of its organization, inspected by the first worker to ask.
    conn = op.get_bind()
    used = conn.execute(
        sa.text(
            "SELECT DISTINCT tm.organization_id, t.ee_image FROM templates t JOIN teams tm ON tm.id = t.team_id "
            "UNION SELECT DISTINCT organization_id, ee_image FROM inventory_sources s "
            "JOIN inventories i ON i.id = s.inventory_id WHERE s.ee_image IS NOT NULL"
        )
    ).all()
    taken: dict = {}
    for org, image in sorted(used, key=lambda r: (str(r[0]), r[1])):
        ee_id = uuid.uuid4()
        name = name_for(image, taken.setdefault(org, set()))
        conn.execute(
            sa.text(
                "INSERT INTO execution_environments (id, organization_id, name, image, pull, inspection_status) "
                "VALUES (:id, :org, :name, :image, 'missing', 'pending')"
            ),
            {"id": ee_id, "org": org, "name": name, "image": image},
        )
    conn.execute(
        sa.text(
            "UPDATE templates t SET execution_environment_id = e.id FROM teams tm, execution_environments e "
            "WHERE tm.id = t.team_id AND e.organization_id = tm.organization_id AND e.team_id IS NULL "
            "AND e.image = t.ee_image"
        )
    )
    conn.execute(
        sa.text(
            "UPDATE inventory_sources s SET execution_environment_id = e.id FROM inventories i, execution_environments e "
            "WHERE i.id = s.inventory_id AND e.organization_id = i.organization_id AND e.team_id IS NULL "
            "AND e.image = s.ee_image"
        )
    )
    conn.execute(
        sa.text(
            "UPDATE jobs j SET execution_environment_id = e.id FROM execution_environments e "
            "WHERE e.organization_id = j.organization_id AND e.team_id IS NULL AND e.image = j.ee_image"
        )
    )

    op.alter_column("templates", "execution_environment_id", nullable=False)
    op.create_foreign_key(
        "templates_execution_environment_id_fkey",
        "templates",
        "execution_environments",
        ["execution_environment_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "inventory_sources_execution_environment_id_fkey",
        "inventory_sources",
        "execution_environments",
        ["execution_environment_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "jobs_execution_environment_id_fkey",
        "jobs",
        "execution_environments",
        ["execution_environment_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.execute(NEW_VIEW)
    op.drop_column("templates", "ee_image")
    op.drop_column("inventory_sources", "ee_image")


def downgrade() -> None:
    op.add_column("templates", sa.Column("ee_image", sa.Text(), nullable=True))
    op.add_column("inventory_sources", sa.Column("ee_image", sa.Text(), nullable=True))
    op.execute(
        "UPDATE templates t SET ee_image = e.image FROM execution_environments e "
        "WHERE e.id = t.execution_environment_id"
    )
    op.execute(
        "UPDATE inventory_sources s SET ee_image = e.image FROM execution_environments e "
        "WHERE e.id = s.execution_environment_id"
    )
    op.alter_column("templates", "ee_image", nullable=False)
    op.execute(OLD_VIEW)
    for table in ("templates", "inventory_sources", "jobs"):
        op.drop_column(table, "execution_environment_id")
    op.drop_column("workers", "images")
    op.execute("DELETE FROM grants WHERE execution_environment_id IS NOT NULL")
    op.execute("ALTER TABLE grants DROP CONSTRAINT grants_one_scope")
    op.execute("ALTER TABLE grants DROP CONSTRAINT grants_principal_scope_key")
    op.drop_column("grants", "execution_environment_id")
    _grant_constraints(SCOPES_BEFORE)
    op.drop_table("execution_environments")
    op.execute("DELETE FROM credentials WHERE kind = 'registry'")
