# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""job summaries, event result columns, stats views

Revision ID: 8c2e5f0a91d7
Revises: 3f1c9a7d2b40

The stats schema holds read-only views for Grafana. The role glodrik_stats
(NOLOGIN) may read them and nothing else; the views run with their owner's
rights, so it needs no access to the tables. A login role for Grafana is
created by the deployment and made a member of glodrik_stats. Creating the
role needs CREATEROLE. Later migrations that add views grant SELECT again.
"""

from alembic import op
import sqlalchemy as sa


revision = "8c2e5f0a91d7"
down_revision = "3f1c9a7d2b40"
branch_labels = None
depends_on = None

COUNTS = ["ok", "changed", "failed", "ignored", "unreachable", "skipped"]


def _counts():
    return [sa.Column(c, sa.Integer(), nullable=False) for c in COUNTS]


VIEWS = """
CREATE SCHEMA stats;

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
       j.output_deleted_at IS NOT NULL AS output_deleted
FROM jobs j;

CREATE VIEW stats.job_hosts AS
SELECT s.job_id, s.host, s.ok, s.changed, s.failed, s.ignored, s.unreachable, s.skipped, s.rescued,
       s.started_at, s.finished_at, s.duration,
       j.created_at AS job_created_at, j.status AS job_status, j.template_id, j.template_name, j.inventory_id
FROM job_host_summaries s JOIN jobs j ON j.id = s.job_id;

CREATE VIEW stats.job_tasks AS
SELECT s.job_id, s.play, s.task, s.task_path, s.action, s.hosts,
       s.ok, s.changed, s.failed, s.ignored, s.unreachable, s.skipped,
       s.duration_total, s.duration_max, s.started_at, s.finished_at,
       j.created_at AS job_created_at, j.status AS job_status, j.template_id, j.template_name
FROM job_task_stats s JOIN jobs j ON j.id = s.job_id;

CREATE VIEW stats.job_modules AS
SELECT s.job_id, s.action, s.count, s.ok, s.changed, s.failed, s.ignored, s.unreachable, s.skipped,
       s.duration_total,
       j.created_at AS job_created_at, j.status AS job_status, j.template_id, j.template_name
FROM job_module_stats s JOIN jobs j ON j.id = s.job_id;

-- Single results while a job's events are kept (retention): for timelines of
-- one job. Metadata only, never the output or the module's result.
CREATE VIEW stats.task_results AS
SELECT e.job_id, e.counter, e.host, e.task, e.action, e.status, e.started, e.ended, e.duration,
       j.template_id, j.template_name
FROM job_events e JOIN jobs j ON j.id = e.job_id
WHERE e.status IS NOT NULL AND e.event NOT LIKE 'runner_item_on_%';

DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'glodrik_stats') THEN
        CREATE ROLE glodrik_stats NOLOGIN;
    END IF;
END $$;
GRANT USAGE ON SCHEMA stats TO glodrik_stats;
GRANT SELECT ON ALL TABLES IN SCHEMA stats TO glodrik_stats;
"""

BACKFILL = """
UPDATE job_events SET
    status = CASE
        WHEN event IN ('runner_on_ok', 'runner_item_on_ok', 'runner_on_async_ok') THEN
            CASE WHEN data->'event_data'->'res'->>'changed' = 'true' THEN 'changed' ELSE 'ok' END
        WHEN event IN ('runner_on_failed', 'runner_item_on_failed', 'runner_on_async_failed') THEN
            CASE WHEN data->'event_data'->>'ignore_errors' = 'true' THEN 'ignored' ELSE 'failed' END
        WHEN event = 'runner_on_unreachable' THEN 'unreachable'
        WHEN event IN ('runner_on_skipped', 'runner_item_on_skipped') THEN 'skipped'
    END,
    task_uuid = left(data->'event_data'->>'task_uuid', 64),
    action = left(coalesce(data->'event_data'->>'resolved_action', data->'event_data'->>'task_action'), 255),
    started = (data->'event_data'->>'start')::timestamptz,
    ended = (data->'event_data'->>'end')::timestamptz,
    duration = CASE WHEN jsonb_typeof(data->'event_data'->'duration') = 'number'
                    THEN (data->'event_data'->>'duration')::float END;

UPDATE jobs SET inventory_id = t.inventory_id FROM templates t WHERE jobs.template_id = t.id;
"""


def upgrade() -> None:
    op.add_column("jobs", sa.Column("inventory_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_jobs_inventory_id"), "jobs", ["inventory_id"], unique=False)
    op.create_foreign_key(
        "jobs_inventory_id_fkey", "jobs", "inventories", ["inventory_id"], ["id"], ondelete="SET NULL"
    )
    op.add_column("jobs", sa.Column("summarized_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("jobs", sa.Column("output_deleted_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column("job_events", sa.Column("status", sa.String(length=20), nullable=True))
    op.add_column("job_events", sa.Column("task_uuid", sa.String(length=64), nullable=True))
    op.add_column("job_events", sa.Column("action", sa.String(length=255), nullable=True))
    op.add_column("job_events", sa.Column("started", sa.DateTime(timezone=True), nullable=True))
    op.add_column("job_events", sa.Column("ended", sa.DateTime(timezone=True), nullable=True))
    op.add_column("job_events", sa.Column("duration", sa.Float(), nullable=True))
    op.create_index("ix_job_events_job_id_host", "job_events", ["job_id", "host"], unique=False)

    op.create_table(
        "job_host_summaries",
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("host", sa.String(length=253), nullable=False),
        *_counts(),
        sa.Column("rescued", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("job_id", "host"),
    )
    op.create_index(op.f("ix_job_host_summaries_host"), "job_host_summaries", ["host"], unique=False)
    op.create_table(
        "job_task_stats",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("play", sa.Text(), nullable=True),
        sa.Column("task", sa.Text(), nullable=True),
        sa.Column("task_path", sa.Text(), nullable=True),
        sa.Column("action", sa.String(length=255), nullable=True),
        sa.Column("hosts", sa.Integer(), nullable=False),
        sa.Column("duration_total", sa.Float(), nullable=False),
        sa.Column("duration_max", sa.Float(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        *_counts(),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_job_task_stats_job_id"), "job_task_stats", ["job_id"], unique=False)
    op.create_table(
        "job_module_stats",
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=255), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("duration_total", sa.Float(), nullable=False),
        *_counts(),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("job_id", "action"),
    )
    op.create_index(op.f("ix_job_module_stats_action"), "job_module_stats", ["action"], unique=False)

    op.execute(BACKFILL)
    op.execute(VIEWS)


def downgrade() -> None:
    op.execute("DROP SCHEMA stats CASCADE")  # the role stays: other databases may use it
    op.drop_index(op.f("ix_job_module_stats_action"), table_name="job_module_stats")
    op.drop_table("job_module_stats")
    op.drop_index(op.f("ix_job_task_stats_job_id"), table_name="job_task_stats")
    op.drop_table("job_task_stats")
    op.drop_index(op.f("ix_job_host_summaries_host"), table_name="job_host_summaries")
    op.drop_table("job_host_summaries")
    op.drop_index("ix_job_events_job_id_host", table_name="job_events")
    for c in ("duration", "ended", "started", "action", "task_uuid", "status"):
        op.drop_column("job_events", c)
    op.drop_column("jobs", "output_deleted_at")
    op.drop_column("jobs", "summarized_at")
    op.drop_constraint("jobs_inventory_id_fkey", "jobs", type_="foreignkey")
    op.drop_index(op.f("ix_jobs_inventory_id"), table_name="jobs")
    op.drop_column("jobs", "inventory_id")
