# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""organizations, teams, owners

Revision ID: 9d4a6c2e7f13
Revises: 5b7d3e19c4a2

Every credential, gateway, inventory and project gets an owner: a team, or
the organization itself (team_id null). Folders and templates belong to a
team, jobs to the template's team. Names are unique per owner instead of
globally. Existing data moves to the organization "Default" and its team
"Default". The stats views gain the owner columns (appended, as CREATE OR
REPLACE VIEW requires) and views of organizations and teams.
"""

from alembic import op
import sqlalchemy as sa


revision = "9d4a6c2e7f13"
down_revision = "5b7d3e19c4a2"
branch_labels = None
depends_on = None

OWNED = ["credentials", "gateways", "inventories", "projects"]

VIEWS = """
CREATE OR REPLACE VIEW stats.folders AS
WITH RECURSIVE tree AS (
    SELECT id, name, parent_id, name::text AS path, team_id FROM folders WHERE parent_id IS NULL
    UNION ALL
    SELECT f.id, f.name, f.parent_id, tree.path || ' / ' || f.name, f.team_id
    FROM folders f JOIN tree ON f.parent_id = tree.id
)
SELECT id, name, parent_id, path, team_id FROM tree;

CREATE OR REPLACE VIEW stats.inventories AS SELECT id, name, organization_id, team_id FROM inventories;

CREATE OR REPLACE VIEW stats.templates AS
SELECT t.id, t.name, t.folder_id, coalesce(f.path, '') AS folder, t.playbook, t.inventory_id, t.ee_image,
       t.created_at, t.team_id
FROM templates t LEFT JOIN stats.folders f ON f.id = t.folder_id;

CREATE OR REPLACE VIEW stats.jobs AS
SELECT j.id, j.template_id, j.template_name, j.inventory_id, j.status, j.rc, j.worker,
       j.created_at, j.started_at, j.finished_at,
       extract(epoch FROM j.finished_at - j.started_at)::float AS duration,
       jsonb_array_length(j.scope) AS hosts,
       j.summarized_at IS NOT NULL AS summarized,
       j.output_deleted_at IS NOT NULL AS output_deleted,
       j.launched_by, j.organization_id, j.team_id
FROM jobs j;

CREATE VIEW stats.organizations AS SELECT id, name FROM organizations;
CREATE VIEW stats.teams AS SELECT id, organization_id, name FROM teams;
GRANT SELECT ON stats.organizations, stats.teams TO glodrik_stats;
"""


def _unique(table: str, columns: list[str]) -> None:
    name = f"{table}_{'_'.join(columns)}_key"
    op.execute(f"ALTER TABLE {table} ADD CONSTRAINT {name} UNIQUE NULLS NOT DISTINCT ({', '.join(columns)})")


def _owner_columns(
    table: str, organization: bool, team_nullable: bool, team_ondelete: str = "RESTRICT", org_ondelete: str = "RESTRICT"
) -> None:
    if organization:
        op.add_column(table, sa.Column("organization_id", sa.Uuid(), nullable=True))
        op.execute(f"UPDATE {table} SET organization_id = (SELECT id FROM organizations WHERE name = 'Default')")
        op.alter_column(table, "organization_id", nullable=False)
        op.create_index(op.f(f"ix_{table}_organization_id"), table, ["organization_id"])
        op.create_foreign_key(
            f"{table}_organization_id_fkey", table, "organizations", ["organization_id"], ["id"], ondelete=org_ondelete
        )
    op.add_column(table, sa.Column("team_id", sa.Uuid(), nullable=True))
    op.execute(f"UPDATE {table} SET team_id = (SELECT id FROM teams WHERE name = 'Default')")
    if not team_nullable:
        op.alter_column(table, "team_id", nullable=False)
    op.create_index(op.f(f"ix_{table}_team_id"), table, ["team_id"])
    op.create_foreign_key(f"{table}_team_id_fkey", table, "teams", ["team_id"], ["id"], ondelete=team_ondelete)


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=127), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "teams",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=127), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "name"),
    )
    op.create_index(op.f("ix_teams_organization_id"), "teams", ["organization_id"])
    op.execute("""
        INSERT INTO organizations (id, name, description) VALUES (gen_random_uuid(), 'Default', '');
        INSERT INTO teams (id, organization_id, name, description)
            SELECT gen_random_uuid(), id, 'Default', '' FROM organizations WHERE name = 'Default';
    """)

    for table in OWNED:
        _owner_columns(table, organization=True, team_nullable=True)
        op.drop_constraint(f"{table}_name_key", table, type_="unique")
        _unique(table, ["organization_id", "team_id", "name"])
    for table, parent in (("folders", "parent_id"), ("templates", "folder_id")):
        _owner_columns(table, organization=False, team_nullable=False)
        op.drop_constraint(f"{table}_{parent}_name_key", table, type_="unique")
        _unique(table, ["team_id", parent, "name"])
    _owner_columns("jobs", organization=True, team_nullable=True, team_ondelete="SET NULL", org_ondelete="CASCADE")
    op.execute(VIEWS)


def downgrade() -> None:
    op.execute("""
        DROP VIEW stats.organizations, stats.teams;
        DROP VIEW stats.jobs; DROP VIEW stats.templates; DROP VIEW stats.inventories; DROP VIEW stats.folders;
        CREATE VIEW stats.folders AS
        WITH RECURSIVE tree AS (
            SELECT id, name, parent_id, name::text AS path FROM folders WHERE parent_id IS NULL
            UNION ALL
            SELECT f.id, f.name, f.parent_id, tree.path || ' / ' || f.name FROM folders f JOIN tree ON f.parent_id = tree.id
        )
        SELECT id, name, parent_id, path FROM tree;
        CREATE VIEW stats.inventories AS SELECT id, name FROM inventories;
        CREATE VIEW stats.templates AS
        SELECT t.id, t.name, t.folder_id, coalesce(f.path, '') AS folder, t.playbook, t.inventory_id, t.ee_image,
               t.created_at
        FROM templates t LEFT JOIN stats.folders f ON f.id = t.folder_id;
        CREATE VIEW stats.jobs AS
        SELECT j.id, j.template_id, j.template_name, j.inventory_id, j.status, j.rc, j.worker,
               j.created_at, j.started_at, j.finished_at,
               extract(epoch FROM j.finished_at - j.started_at)::float AS duration,
               jsonb_array_length(j.scope) AS hosts,
               j.summarized_at IS NOT NULL AS summarized,
               j.output_deleted_at IS NOT NULL AS output_deleted,
               j.launched_by
        FROM jobs j;
        GRANT SELECT ON stats.folders, stats.inventories, stats.templates, stats.jobs TO glodrik_stats;
    """)
    for table in ("jobs", "folders", "templates", *OWNED):
        if table in ("folders", "templates"):
            parent = "parent_id" if table == "folders" else "folder_id"
            op.drop_constraint(f"{table}_team_id_{parent}_name_key", table, type_="unique")
            op.execute(
                f"ALTER TABLE {table} ADD CONSTRAINT {table}_{parent}_name_key "
                f"UNIQUE NULLS NOT DISTINCT ({parent}, name)"
            )
        elif table in OWNED:
            op.drop_constraint(f"{table}_organization_id_team_id_name_key", table, type_="unique")
            op.create_unique_constraint(f"{table}_name_key", table, ["name"])
        op.drop_column(table, "team_id")
        if table in ("jobs", *OWNED):
            op.drop_column(table, "organization_id")
    op.drop_table("teams")
    op.drop_table("organizations")
