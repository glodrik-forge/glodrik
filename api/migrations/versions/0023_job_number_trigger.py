# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""jobs get a number (#1847) and a trigger

Revision ID: 7c2e9a4f1b58
Revises: 3f8a6d2b9c41

number: a sequence over all jobs, in launch order; earlier jobs are numbered by creation time.
trigger: what started the job: manual (a user's launch or sync), relaunch, webhook (a push), launch (the
sync a launch waits for). Earlier pushes are recognised by launched_by, earlier launch syncs by the jobs
that waited for them; earlier relaunches can't be told apart and stay manual.
"""

from alembic import op
import sqlalchemy as sa


revision = "7c2e9a4f1b58"
down_revision = "3f8a6d2b9c41"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE jobs_number_seq AS bigint")
    op.add_column("jobs", sa.Column("number", sa.BigInteger(), nullable=True))
    op.execute(
        "UPDATE jobs j SET number = n.rn FROM (SELECT id, row_number() OVER (ORDER BY created_at, id) AS rn "
        "FROM jobs) n WHERE j.id = n.id"
    )
    op.execute("SELECT setval('jobs_number_seq', coalesce((SELECT max(number) FROM jobs), 0) + 1, false)")
    op.execute(
        "ALTER TABLE jobs ALTER COLUMN number SET DEFAULT nextval('jobs_number_seq'), ALTER COLUMN number SET NOT NULL"
    )
    op.execute("ALTER SEQUENCE jobs_number_seq OWNED BY jobs.number")
    op.create_unique_constraint("uq_jobs_number", "jobs", ["number"])
    op.add_column("jobs", sa.Column("trigger", sa.String(20), nullable=False, server_default="manual"))
    op.execute("UPDATE jobs SET trigger = 'webhook' WHERE kind = 'project_sync' AND launched_by LIKE 'push (%'")
    op.execute(
        "UPDATE jobs SET trigger = 'launch' WHERE kind = 'project_sync' AND trigger = 'manual' "
        "AND id IN (SELECT sync_job_id FROM jobs WHERE sync_job_id IS NOT NULL)"
    )
    op.create_index("ix_jobs_project_created", "jobs", ["project_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_jobs_project_created", "jobs")
    op.drop_column("jobs", "trigger")
    op.drop_constraint("uq_jobs_number", "jobs")
    op.drop_column("jobs", "number")  # drops the sequence it owns
