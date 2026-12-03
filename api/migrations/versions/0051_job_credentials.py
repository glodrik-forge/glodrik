# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The credentials each job was given, recorded when its spec is built: a credential's Jobs tab (docs:
design/credentials-and-jump-hosts.md). Jobs from before have none.

Revision ID: 5d2f7b9e3c61
Revises: 3b6e8d1f0a27
"""

import sqlalchemy as sa
from alembic import op

revision = "5d2f7b9e3c61"
down_revision = "3b6e8d1f0a27"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "job_credentials",
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "credential_id",
            sa.Uuid(),
            sa.ForeignKey("credentials.id", ondelete="CASCADE"),
            primary_key=True,
            index=True,
        ),
    )


def downgrade() -> None:
    op.drop_table("job_credentials")
