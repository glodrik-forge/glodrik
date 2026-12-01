# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""statistics per organization

Revision ID: 7c1f4b9e2d58
Revises: 2e8b5d71a6c9

Grafana's users can send any SQL to their data source, so the boundary is in
PostgreSQL: each Glodrik organization gets a login role (grafana.py creates it,
listed in grafana_orgs), and every stats view only returns rows of the
organizations mapped to the role running the query. Members of
glodrik_stats_all (NOLOGIN, created here) see everything: that's Grafana's
main organization, for system admins. Views run with their owner's rights,
but current_user is still the querying role, and the mapping table can't be
read by the stats roles.
"""

from alembic import op
import sqlalchemy as sa


revision = '7c1f4b9e2d58'
down_revision = '2e8b5d71a6c9'
branch_labels = None
depends_on = None

VISIBLE = """({col} IN (SELECT g.organization_id FROM public.grafana_orgs g WHERE g.role_name = current_user)
       OR pg_has_role(current_user, 'glodrik_stats_all', 'MEMBER'))"""

VIEWS = """
CREATE OR REPLACE VIEW stats.folders AS
WITH RECURSIVE tree AS (
    SELECT id, name, parent_id, name::text AS path, team_id FROM folders WHERE parent_id IS NULL
    UNION ALL
    SELECT f.id, f.name, f.parent_id, tree.path || ' / ' || f.name, f.team_id
    FROM folders f JOIN tree ON f.parent_id = tree.id
)
SELECT tree.id, tree.name, tree.parent_id, tree.path, tree.team_id FROM tree JOIN teams t ON t.id = tree.team_id
WHERE {v_team};

CREATE OR REPLACE VIEW stats.inventories AS SELECT id, name, organization_id, team_id FROM inventories i
WHERE {v_org};

CREATE OR REPLACE VIEW stats.templates AS
SELECT t.id, t.name, t.folder_id, coalesce(f.path, '') AS folder, t.playbook, t.inventory_id, t.ee_image,
       t.created_at, t.team_id
FROM templates t JOIN teams tm ON tm.id = t.team_id LEFT JOIN stats.folders f ON f.id = t.folder_id
WHERE {v_tm};

CREATE OR REPLACE VIEW stats.jobs AS
SELECT j.id, j.template_id, j.template_name, j.inventory_id, j.status, j.rc, j.worker,
       j.created_at, j.started_at, j.finished_at,
       extract(epoch FROM j.finished_at - j.started_at)::float AS duration,
       jsonb_array_length(j.scope) AS hosts,
       j.summarized_at IS NOT NULL AS summarized,
       j.output_deleted_at IS NOT NULL AS output_deleted,
       j.launched_by, j.organization_id, j.team_id
FROM jobs j WHERE {v_job};

CREATE OR REPLACE VIEW stats.job_hosts AS
SELECT s.job_id, s.host, s.ok, s.changed, s.failed, s.ignored, s.unreachable, s.skipped, s.rescued,
       s.started_at, s.finished_at, s.duration,
       j.created_at AS job_created_at, j.status AS job_status, j.template_id, j.template_name, j.inventory_id
FROM job_host_summaries s JOIN jobs j ON j.id = s.job_id WHERE {v_job};

CREATE OR REPLACE VIEW stats.job_tasks AS
SELECT s.job_id, s.play, s.task, s.task_path, s.action, s.hosts,
       s.ok, s.changed, s.failed, s.ignored, s.unreachable, s.skipped,
       s.duration_total, s.duration_max, s.started_at, s.finished_at,
       j.created_at AS job_created_at, j.status AS job_status, j.template_id, j.template_name
FROM job_task_stats s JOIN jobs j ON j.id = s.job_id WHERE {v_job};

CREATE OR REPLACE VIEW stats.job_modules AS
SELECT s.job_id, s.action, s.count, s.ok, s.changed, s.failed, s.ignored, s.unreachable, s.skipped,
       s.duration_total,
       j.created_at AS job_created_at, j.status AS job_status, j.template_id, j.template_name
FROM job_module_stats s JOIN jobs j ON j.id = s.job_id WHERE {v_job};

CREATE OR REPLACE VIEW stats.task_results AS
SELECT e.job_id, e.counter, e.host, e.task, e.action, e.status, e.started, e.ended, e.duration,
       j.template_id, j.template_name
FROM job_events e JOIN jobs j ON j.id = e.job_id
WHERE e.status IS NOT NULL AND e.event NOT LIKE 'runner_item_on_%' AND {v_job};

CREATE OR REPLACE VIEW stats.organizations AS SELECT id, name FROM organizations o WHERE {v_o};
CREATE OR REPLACE VIEW stats.teams AS SELECT id, organization_id, name FROM teams t WHERE {v_t};
""".format(v_team=VISIBLE.format(col="t.organization_id"), v_org=VISIBLE.format(col="i.organization_id"),
           v_tm=VISIBLE.format(col="tm.organization_id"), v_job=VISIBLE.format(col="j.organization_id"),
           v_o=VISIBLE.format(col="o.id"), v_t=VISIBLE.format(col="t.organization_id"))


def upgrade() -> None:
    op.execute("""DO $$ BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'glodrik_stats_all') THEN
            CREATE ROLE glodrik_stats_all NOLOGIN;
        END IF;
    END $$""")
    op.create_table(
        'grafana_orgs',
        # No foreign key: the row outlives a deleted organization until the sync removed its
        # role and Grafana organization.
        sa.Column('organization_id', sa.Uuid(), nullable=False),
        sa.Column('role_name', sa.String(length=63), nullable=False),
        sa.Column('grafana_org_id', sa.Integer(), nullable=True),
        sa.Column('dashboards_hash', sa.String(length=64), nullable=True),
        sa.Column('synced_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('organization_id'),
        sa.UniqueConstraint('role_name'),
    )
    op.execute(VIEWS)


def downgrade() -> None:
    op.execute(VIEWS.replace(VISIBLE.format(col="t.organization_id"), "true")
               .replace(VISIBLE.format(col="i.organization_id"), "true")
               .replace(VISIBLE.format(col="tm.organization_id"), "true")
               .replace(VISIBLE.format(col="j.organization_id"), "true")
               .replace(VISIBLE.format(col="o.id"), "true"))
    op.drop_table('grafana_orgs')
