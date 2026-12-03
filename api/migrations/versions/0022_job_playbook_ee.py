# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""jobs record their playbook and EE image; both in stats.jobs

Revision ID: 3f8a6d2b9c41
Revises: 9e4b1c7d2f36

For the project statistics (playbook usage, filtering by execution environment): the template's values at
launch, since templates change. Earlier jobs get their template's current values where it still exists.
New view columns go at the end, as CREATE OR REPLACE VIEW requires.
"""

from alembic import op
import sqlalchemy as sa


revision = "3f8a6d2b9c41"
down_revision = "9e4b1c7d2f36"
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
       j.kind, j.project_id, j.project_branch{{extra}}
FROM jobs j WHERE {VISIBLE};
"""


def upgrade() -> None:
    op.add_column("jobs", sa.Column("playbook", sa.Text(), nullable=True))
    op.add_column("jobs", sa.Column("ee_image", sa.Text(), nullable=True))
    op.execute(
        "UPDATE jobs j SET playbook = t.playbook, ee_image = t.ee_image FROM templates t "
        "WHERE j.template_id = t.id AND j.kind = 'playbook'"
    )
    op.execute(VIEW.format(extra=",\n       j.playbook, j.ee_image"))
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA stats TO glodrik_stats")


def downgrade() -> None:
    op.execute("DROP VIEW stats.jobs")
    op.execute(VIEW.format(extra=""))
    op.execute("GRANT SELECT ON ALL TABLES IN SCHEMA stats TO glodrik_stats")
    op.drop_column("jobs", "ee_image")
    op.drop_column("jobs", "playbook")
