# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The notifiers attached to a job's places while it ran, recorded with its status changes: a notifier's Jobs tab
(docs: design/notifications.md). Jobs from before have only those it sent something about.

Revision ID: 8a4c6e2f9b13
Revises: 5d2f7b9e3c61
"""

import sqlalchemy as sa
from alembic import op

revision = "8a4c6e2f9b13"
down_revision = "5d2f7b9e3c61"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "job_notifiers",
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "notifier_id", sa.Uuid(), sa.ForeignKey("notifiers.id", ondelete="CASCADE"), primary_key=True, index=True
        ),
    )


def downgrade() -> None:
    op.drop_table("job_notifiers")
