# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""notifications: notifiers, their subscriptions and the outbox

Revision ID: 9e4b2c6a8d13
Revises: 7a3d1f5e9b62

Docs: design/notifications.md.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "9e4b2c6a8d13"
down_revision = "7a3d1f5e9b62"
branch_labels = None
depends_on = None

SCOPES = ("organization", "team", "folder", "template", "project", "inventory")


def upgrade() -> None:
    op.create_table(
        "notifiers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("team_id", sa.Uuid(), sa.ForeignKey("teams.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("name", sa.String(63), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("kind", sa.String(20), nullable=False, server_default="email"),
        sa.Column("credential_id", sa.Uuid(), sa.ForeignKey("credentials.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("sender", sa.String(254), nullable=False),
        sa.Column("recipients", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("notify_launcher", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "team_id", "name", postgresql_nulls_not_distinct=True),
    )
    for col in ("organization_id", "team_id", "credential_id"):
        op.create_index(f"ix_notifiers_{col}", "notifiers", [col])
    op.create_table(
        "notification_subscriptions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("notifier_id", sa.Uuid(), sa.ForeignKey("notifiers.id", ondelete="CASCADE"), nullable=False),
        *[
            sa.Column(
                f"{s}_id",
                sa.Uuid(),
                sa.ForeignKey(f"{s}s.id" if s != "inventory" else "inventories.id", ondelete="CASCADE"),
                nullable=True,
            )
            for s in SCOPES
        ],
        sa.Column("events", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            " + ".join(f"({s}_id IS NOT NULL)::int" for s in SCOPES) + " = 1",
            name="notification_subscriptions_one_scope",
        ),
        sa.UniqueConstraint("notifier_id", *[f"{s}_id" for s in SCOPES], postgresql_nulls_not_distinct=True),
    )
    for col in ("notifier_id", *[f"{s}_id" for s in SCOPES]):
        op.create_index(f"ix_notification_subscriptions_{col}", "notification_subscriptions", [col])
    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("notifier_id", sa.Uuid(), sa.ForeignKey("notifiers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event", sa.String(20), nullable=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("schedule_id", sa.Uuid(), sa.ForeignKey("schedules.id", ondelete="SET NULL"), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("recipients", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    for col in ("notifier_id", "job_id", "schedule_id", "status", "next_attempt_at"):
        op.create_index(f"ix_notifications_{col}", "notifications", [col])


def downgrade() -> None:
    op.drop_table("notifications")
    op.drop_table("notification_subscriptions")
    op.drop_table("notifiers")
