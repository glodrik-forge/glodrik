# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library's git sources, scheduled syncs of remote sources, and notifications for namespaces and remote sources

Revision ID: 9d4b2e7c1a63
Revises: 3c9e5a1f7b20
"""

import sqlalchemy as sa
from alembic import op

revision = "9d4b2e7c1a63"
down_revision = "3c9e5a1f7b20"
branch_labels = None
depends_on = None

TARGETS = ("template_id", "project_id", "inventory_source_id")
SCOPES = ("organization_id", "team_id", "folder_id", "template_id", "project_id", "inventory_id")
OLD_UNIQUE = "notification_subscriptions_notifier_id_organization_id_team_key"
UNIQUE = "notification_subscriptions_notifier_id_scope_key"


def _one(columns) -> str:
    return " + ".join(f"({c} IS NOT NULL)::int" for c in columns) + " = 1"


def upgrade() -> None:
    op.add_column("library_remote_sources", sa.Column("kind", sa.String(10), nullable=False, server_default="galaxy"))
    op.add_column(
        "library_remote_sources",
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=True),
    )
    op.create_index("ix_library_remote_sources_project_id", "library_remote_sources", ["project_id"])

    op.add_column(
        "schedules",
        sa.Column(
            "remote_source_id",
            sa.Uuid(),
            sa.ForeignKey("library_remote_sources.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.create_index("ix_schedules_remote_source_id", "schedules", ["remote_source_id"])
    op.drop_constraint("schedules_one_target", "schedules", type_="check")
    op.create_check_constraint("schedules_one_target", "schedules", _one((*TARGETS, "remote_source_id")))

    for col, table in (("namespace_id", "library_namespaces"), ("remote_source_id", "library_remote_sources")):
        op.add_column(
            "notification_subscriptions",
            sa.Column(col, sa.Uuid(), sa.ForeignKey(f"{table}.id", ondelete="CASCADE"), nullable=True),
        )
        op.create_index(f"ix_notification_subscriptions_{col}", "notification_subscriptions", [col])
    op.drop_constraint("notification_subscriptions_one_scope", "notification_subscriptions", type_="check")
    op.create_check_constraint(
        "notification_subscriptions_one_scope",
        "notification_subscriptions",
        _one((*SCOPES, "namespace_id", "remote_source_id")),
    )
    op.drop_constraint(OLD_UNIQUE, "notification_subscriptions", type_="unique")
    op.create_unique_constraint(
        UNIQUE,
        "notification_subscriptions",
        ["notifier_id", *SCOPES, "namespace_id", "remote_source_id"],
        postgresql_nulls_not_distinct=True,
    )


def downgrade() -> None:
    op.execute("DELETE FROM notification_subscriptions WHERE namespace_id IS NOT NULL OR remote_source_id IS NOT NULL")
    op.drop_constraint(UNIQUE, "notification_subscriptions", type_="unique")
    op.create_unique_constraint(
        OLD_UNIQUE, "notification_subscriptions", ["notifier_id", *SCOPES], postgresql_nulls_not_distinct=True
    )
    op.drop_constraint("notification_subscriptions_one_scope", "notification_subscriptions", type_="check")
    op.create_check_constraint("notification_subscriptions_one_scope", "notification_subscriptions", _one(SCOPES))
    for col in ("remote_source_id", "namespace_id"):
        op.drop_column("notification_subscriptions", col)

    op.execute("DELETE FROM schedules WHERE remote_source_id IS NOT NULL")
    op.drop_constraint("schedules_one_target", "schedules", type_="check")
    op.create_check_constraint("schedules_one_target", "schedules", _one(TARGETS))
    op.drop_column("schedules", "remote_source_id")

    op.execute("DELETE FROM library_remote_sources WHERE kind = 'git'")
    op.drop_column("library_remote_sources", "project_id")
    op.drop_column("library_remote_sources", "kind")
