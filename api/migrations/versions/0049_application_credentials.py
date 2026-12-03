# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Application credentials of templates: environment and NetBox credentials whose variables and files go into the
job's environment, for the playbook's API calls (docs: design/credentials-and-jump-hosts.md, Application credentials).

Revision ID: 7c3a9e5d1b84
Revises: 9e1f4a7c2b56
"""

import sqlalchemy as sa
from alembic import op

revision = "7c3a9e5d1b84"
down_revision = "9e1f4a7c2b56"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "template_application_credentials",
        sa.Column("template_id", sa.Uuid(), sa.ForeignKey("templates.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "credential_id",
            sa.Uuid(),
            sa.ForeignKey("credentials.id", ondelete="RESTRICT"),
            primary_key=True,
            index=True,
        ),
    )


def downgrade() -> None:
    op.drop_table("template_application_credentials")
