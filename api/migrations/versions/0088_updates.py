# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Updates from the UI: the installation's machines, update runs and the available releases

Revision ID: 6b1e8d3f7a42
Revises: 4d7e9a2c6b18
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "6b1e8d3f7a42"
down_revision = "4d7e9a2c6b18"
branch_labels = None
depends_on = None


def _json() -> postgresql.JSONB:
    return postgresql.JSONB()


def upgrade() -> None:
    op.add_column("teams", sa.Column("system", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("jobs", sa.Column("excluded_worker", sa.String(127), nullable=True))
    op.add_column("jobs", sa.Column("held_until", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "machines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(253), nullable=False, unique=True),
        sa.Column("instance", sa.String(253), nullable=False),
        sa.Column("address", sa.String(253), server_default="", nullable=False),
        sa.Column("port", sa.Integer(), nullable=True),
        sa.Column("services", _json(), nullable=False),
        sa.Column("version", sa.String(63), server_default="", nullable=False),
        sa.Column("fixed", _json(), nullable=False),
        sa.Column("local", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("host_id", sa.Uuid(), sa.ForeignKey("hosts.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("gateway_id", sa.Uuid(), sa.ForeignKey("gateways.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_machines_host_id", "machines", ["host_id"])
    op.create_index("ix_machines_gateway_id", "machines", ["gateway_id"])
    op.create_table(
        "update_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("version", sa.String(63), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("stop_requested", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("trigger", sa.String(20), nullable=False),
        sa.Column("extra_vars", _json(), nullable=False),
        sa.Column("schedule_id", sa.Uuid(), sa.ForeignKey("schedules.id", ondelete="SET NULL"), nullable=True),
        sa.Column("launched_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("launched_by", sa.String(150), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_update_runs_schedule_id", "update_runs", ["schedule_id"])
    op.create_index("ix_update_runs_launched_by_id", "update_runs", ["launched_by_id"])
    # One run at a time.
    op.create_index(
        "ix_update_runs_running", "update_runs", ["status"], unique=True, postgresql_where=sa.text("status = 'running'")
    )
    op.create_table(
        "update_steps",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("update_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("machine_id", sa.Uuid(), sa.ForeignKey("machines.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(253), nullable=False),
        sa.Column("from_version", sa.String(63), server_default="", nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("run_id", "position"),
    )
    op.create_index("ix_update_steps_run_id", "update_steps", ["run_id"])
    op.create_index("ix_update_steps_machine_id", "update_steps", ["machine_id"])
    op.create_index("ix_update_steps_job_id", "update_steps", ["job_id"])
    op.create_table(
        "release_checks",
        sa.Column("image", sa.String(500), primary_key=True),
        sa.Column("tags", _json(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("release_checks")
    op.drop_table("update_steps")
    op.drop_table("update_runs")
    op.drop_table("machines")
    op.drop_column("jobs", "held_until")
    op.drop_column("jobs", "excluded_worker")
    op.drop_column("teams", "system")
