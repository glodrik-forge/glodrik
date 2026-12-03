# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Variable previews: a template's playbook's variables for one host, worked out by Ansible on a worker (docs:
design/variables-and-inventory.md, "Variable view").

Revision ID: 9b4e6f2a7c31
Revises: 7e2a9c4d1b58
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "9b4e6f2a7c31"
down_revision = "7e2a9c4d1b58"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "variable_previews",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "template_id", sa.Uuid(), sa.ForeignKey("templates.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("host", sa.String(253), nullable=False),
        sa.Column("requested_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), index=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("worker", sa.String(253)),
        sa.Column("project_revision", sa.String(64)),
        sa.Column("project_branch", sa.String(255)),
        sa.Column("project_submodules", JSONB(), nullable=False),
        sa.Column("project_content_revision", sa.String(64)),
        sa.Column("result", JSONB()),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("variable_previews")
