# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""stats.jobs gets the commit a job ran (or a sync fetched), for the syncs in the project statistics

Revision ID: 5d1f8b3e7a92
Revises: 7c2e9a4f1b58
"""

from alembic import op


revision = "5d1f8b3e7a92"
down_revision = "7c2e9a4f1b58"
branch_labels = None
depends_on = None

VISIBLE = """(j.organization_id IN (SELECT g.organization_id FROM public.grafana_orgs g WHERE g.role_name = current_user)
       OR pg_has_role(current_user, 'glodrik_stats_all', 'MEMBER'))"""

VIEW = f"""
CREATE OR REPLACE VIEW stats.jobs AS
SELECT j.id, j.template_id, j.template_name, j.inventory_id, j.status, j.rc, j.worker,
       j.created_at, j.started_at, j.finished_at,
       extract(epoch FROM j.finished_at - j.started_at)::float AS duration,
       jsonb_array_length(j.scope) AS hosts,
       j.summarized_at IS NOT NULL AS summarized,
       j.output_deleted_at IS NOT NULL AS output_deleted,
       j.launched_by, j.organization_id, j.team_id,
       j.kind, j.project_id, j.project_branch,
       j.playbook, j.ee_image{{extra}}
FROM jobs j WHERE {VISIBLE};
"""


def upgrade() -> None:
    op.execute(VIEW.format(extra=", j.project_revision"))
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA stats TO glodrik_stats")


def downgrade() -> None:
    op.execute("DROP VIEW stats.jobs")
    op.execute(VIEW.format(extra=""))
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA stats TO glodrik_stats")
