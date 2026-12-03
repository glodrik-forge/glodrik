# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""several webhook secrets per project; sync on push as a project setting

Revision ID: 9e4b1c7d2f36
Revises: 7c3d9e1f5a20

Sync on push is turned on in the project's settings; its secrets are made on the Permissions tab, several
per project (rotation without a gap, mirrors). The existing secret becomes one named "default"; it was
encrypted for its project, as the new ones are, so it's copied as it is.
"""

from alembic import op
import sqlalchemy as sa


revision = "9e4b1c7d2f36"
down_revision = "7c3d9e1f5a20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_webhook_secrets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(63), nullable=False),
        sa.Column("secret", sa.LargeBinary(), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "name"),
    )
    op.create_index("ix_project_webhook_secrets_project_id", "project_webhook_secrets", ["project_id"])
    op.add_column("projects", sa.Column("sync_on_push", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("projects", "sync_on_push", server_default=None)
    op.execute(
        "INSERT INTO project_webhook_secrets (id, project_id, name, secret) "
        "SELECT gen_random_uuid(), id, 'default', webhook_secret FROM projects WHERE webhook_secret IS NOT NULL"
    )
    op.execute("UPDATE projects SET sync_on_push = true WHERE webhook_secret IS NOT NULL")
    op.drop_column("projects", "webhook_secret")


def downgrade() -> None:
    op.add_column("projects", sa.Column("webhook_secret", sa.LargeBinary(), nullable=True))
    op.execute(
        "UPDATE projects p SET webhook_secret = s.secret FROM (SELECT DISTINCT ON (project_id) project_id, secret "
        "FROM project_webhook_secrets ORDER BY project_id, created_at DESC) s "
        "WHERE s.project_id = p.id AND p.sync_on_push"
    )
    op.drop_column("projects", "sync_on_push")
    op.drop_index("ix_project_webhook_secrets_project_id", "project_webhook_secrets")
    op.drop_table("project_webhook_secrets")
