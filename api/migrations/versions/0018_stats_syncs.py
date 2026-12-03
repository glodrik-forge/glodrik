# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""project syncs apart in the statistics

Revision ID: 5d8a2c7e1b94
Revises: 7e3b9d1f5a82

stats.jobs gets the kind (playbook or project_sync), the project and the branch, so dashboards count
playbook jobs and syncs apart. The per-host, per-task and per-module views only cover playbook jobs: a
sync runs Glodrik's own playbook on localhost, which isn't a host of anyone's inventory. New columns go at
the end, as CREATE OR REPLACE VIEW requires.
"""

from alembic import op


revision = "5d8a2c7e1b94"
down_revision = "7e3b9d1f5a82"
branch_labels = None
depends_on = None

VISIBLE = """(j.organization_id IN (SELECT g.organization_id FROM public.grafana_orgs g WHERE g.role_name = current_user)
       OR pg_has_role(current_user, 'glodrik_stats_all', 'MEMBER'))"""


def views(playbooks_only: str) -> str:
    return f"""
CREATE OR REPLACE VIEW stats.jobs AS
SELECT j.id, j.template_id, j.template_name, j.inventory_id, j.status, j.rc, j.worker,
       j.created_at, j.started_at, j.finished_at,
       extract(epoch FROM j.finished_at - j.started_at)::float AS duration,
       jsonb_array_length(j.scope) AS hosts,
       j.summarized_at IS NOT NULL AS summarized,
       j.output_deleted_at IS NOT NULL AS output_deleted,
       j.launched_by, j.organization_id, j.team_id,
       j.kind, j.project_id, j.project_branch
FROM jobs j WHERE {VISIBLE};

CREATE OR REPLACE VIEW stats.job_hosts AS
SELECT s.job_id, s.host, s.ok, s.changed, s.failed, s.ignored, s.unreachable, s.skipped, s.rescued,
       s.started_at, s.finished_at, s.duration,
       j.created_at AS job_created_at, j.status AS job_status, j.template_id, j.template_name, j.inventory_id
FROM job_host_summaries s JOIN jobs j ON j.id = s.job_id WHERE {VISIBLE}{playbooks_only};

CREATE OR REPLACE VIEW stats.job_tasks AS
SELECT s.job_id, s.play, s.task, s.task_path, s.action, s.hosts,
       s.ok, s.changed, s.failed, s.ignored, s.unreachable, s.skipped,
       s.duration_total, s.duration_max, s.started_at, s.finished_at,
       j.created_at AS job_created_at, j.status AS job_status, j.template_id, j.template_name
FROM job_task_stats s JOIN jobs j ON j.id = s.job_id WHERE {VISIBLE}{playbooks_only};

CREATE OR REPLACE VIEW stats.job_modules AS
SELECT s.job_id, s.action, s.count, s.ok, s.changed, s.failed, s.ignored, s.unreachable, s.skipped,
       s.duration_total,
       j.created_at AS job_created_at, j.status AS job_status, j.template_id, j.template_name
FROM job_module_stats s JOIN jobs j ON j.id = s.job_id WHERE {VISIBLE}{playbooks_only};

CREATE OR REPLACE VIEW stats.task_results AS
SELECT e.job_id, e.counter, e.host, e.task, e.action, e.status, e.started, e.ended, e.duration,
       j.template_id, j.template_name
FROM job_events e JOIN jobs j ON j.id = e.job_id
WHERE e.status IS NOT NULL AND e.event NOT LIKE 'runner_item_on_%' AND {VISIBLE}{playbooks_only};
"""


def upgrade() -> None:
    op.execute(views(" AND j.kind = 'playbook'"))


def downgrade() -> None:
    # Columns can't be dropped from a view in place.
    op.execute("DROP VIEW stats.jobs")
    op.execute(
        views("").replace(
            """,
       j.kind, j.project_id, j.project_branch""",
            "",
        )
    )
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA stats TO glodrik_stats")
