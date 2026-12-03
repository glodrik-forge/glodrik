# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Grafana removed: the stats views see every organization again

Revision ID: 4a9c2e7f1d36
Revises: 8b6e2d4a1c73

Glodrik draws its charts itself from the API (docs: design/jobs-and-insights.md, "Charts: Glodrik's own"),
so the per-organization stats roles of the Grafana sync, their mapping (grafana_orgs) and glodrik_stats_all
go. The stats views stay as a read-only interface for an operator's own tools: a login role made a member
of glodrik_stats reads all of them, for every organization. The views are recreated whole, with every
column added since 0009, as their current definition in one place.
"""

from alembic import op
import sqlalchemy as sa


revision = "4a9c2e7f1d36"
down_revision = "8b6e2d4a1c73"
branch_labels = None
depends_on = None

FILTERED = """({col} IN (SELECT g.organization_id FROM public.grafana_orgs g WHERE g.role_name = current_user)
       OR pg_has_role(current_user, 'glodrik_stats_all', 'MEMBER'))"""

VIEWS = """
CREATE VIEW stats.organizations AS SELECT id, name FROM organizations o WHERE {o};
CREATE VIEW stats.teams AS SELECT id, organization_id, name FROM teams t WHERE {t};

CREATE VIEW stats.folders AS
WITH RECURSIVE tree AS (
    SELECT id, name, parent_id, name::text AS path, team_id FROM folders WHERE parent_id IS NULL
    UNION ALL
    SELECT f.id, f.name, f.parent_id, tree.path || ' / ' || f.name, f.team_id
    FROM folders f JOIN tree ON f.parent_id = tree.id
)
SELECT tree.id, tree.name, tree.parent_id, tree.path, tree.team_id FROM tree JOIN teams t ON t.id = tree.team_id
WHERE {t};

CREATE VIEW stats.inventories AS SELECT id, name, organization_id, team_id FROM inventories i WHERE {i};

CREATE VIEW stats.templates AS
SELECT t.id, t.name, t.folder_id, coalesce(f.path, '') AS folder, t.playbook, t.inventory_id, t.ee_image,
       t.created_at, t.team_id
FROM templates t JOIN teams tm ON tm.id = t.team_id LEFT JOIN stats.folders f ON f.id = t.folder_id
WHERE {tm};

CREATE VIEW stats.jobs AS
SELECT j.id, j.template_id, j.template_name, j.inventory_id, j.status, j.rc, j.worker,
       j.created_at, j.started_at, j.finished_at,
       extract(epoch FROM j.finished_at - j.started_at)::float AS duration,
       jsonb_array_length(j.scope) AS hosts,
       j.summarized_at IS NOT NULL AS summarized,
       j.output_deleted_at IS NOT NULL AS output_deleted,
       j.launched_by, j.organization_id, j.team_id,
       j.kind, j.project_id, j.project_branch,
       j.playbook, j.ee_image, j.project_revision
FROM jobs j WHERE {j};

CREATE VIEW stats.job_hosts AS
SELECT s.job_id, s.host, s.ok, s.changed, s.failed, s.ignored, s.unreachable, s.skipped, s.rescued,
       s.started_at, s.finished_at, s.duration,
       j.created_at AS job_created_at, j.status AS job_status, j.template_id, j.template_name, j.inventory_id
FROM job_host_summaries s JOIN jobs j ON j.id = s.job_id WHERE {j} AND j.kind = 'playbook';

CREATE VIEW stats.job_tasks AS
SELECT s.job_id, s.play, s.task, s.task_path, s.action, s.hosts,
       s.ok, s.changed, s.failed, s.ignored, s.unreachable, s.skipped,
       s.duration_total, s.duration_max, s.started_at, s.finished_at,
       j.created_at AS job_created_at, j.status AS job_status, j.template_id, j.template_name
FROM job_task_stats s JOIN jobs j ON j.id = s.job_id WHERE {j} AND j.kind = 'playbook';

CREATE VIEW stats.job_modules AS
SELECT s.job_id, s.action, s.count, s.ok, s.changed, s.failed, s.ignored, s.unreachable, s.skipped,
       s.duration_total,
       j.created_at AS job_created_at, j.status AS job_status, j.template_id, j.template_name
FROM job_module_stats s JOIN jobs j ON j.id = s.job_id WHERE {j} AND j.kind = 'playbook';

-- Single results while a job's events are kept (retention). Metadata only, never output or results.
CREATE VIEW stats.task_results AS
SELECT e.job_id, e.counter, e.host, e.task, e.action, e.status, e.started, e.ended, e.duration,
       j.template_id, j.template_name
FROM job_events e JOIN jobs j ON j.id = e.job_id
WHERE e.status IS NOT NULL AND e.event NOT LIKE 'runner_item_on_%' AND {j} AND j.kind = 'playbook';

GRANT SELECT ON ALL TABLES IN SCHEMA stats TO glodrik_stats;
"""

DROP = """DROP VIEW stats.task_results, stats.job_modules, stats.job_tasks, stats.job_hosts, stats.jobs,
    stats.templates, stats.inventories, stats.folders, stats.teams, stats.organizations"""


def views(filtered: bool) -> str:
    cols = {
        "o": "o.id",
        "t": "t.organization_id",
        "i": "i.organization_id",
        "tm": "tm.organization_id",
        "j": "j.organization_id",
    }
    return VIEWS.format(**{k: FILTERED.format(col=c) if filtered else "true" for k, c in cols.items()})


def upgrade() -> None:
    op.execute(DROP)
    op.execute(views(False))
    op.execute("""DO $$ DECLARE r text; BEGIN
        FOR r IN SELECT role_name FROM grafana_orgs LOOP
            EXECUTE format('DROP ROLE IF EXISTS %I', r);
        END LOOP;
    END $$""")
    op.drop_table("grafana_orgs")
    op.execute("DROP ROLE IF EXISTS glodrik_stats_all")


def downgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'glodrik_stats_all') THEN
            CREATE ROLE glodrik_stats_all NOLOGIN;
        END IF;
    END $$""")
    op.create_table(
        "grafana_orgs",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("role_name", sa.String(length=63), nullable=False),
        sa.Column("grafana_org_id", sa.Integer(), nullable=True),
        sa.Column("dashboards_hash", sa.String(length=64), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("organization_id"),
        sa.UniqueConstraint("role_name"),
    )
    op.execute(DROP)
    op.execute(views(True))
