# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Launch by webhook: templates' switch and secrets (each with its source and status credential); jobs' webhook; the
commit statuses to report

Revision ID: 9c2e7a1d5b38
Revises: 3b9d4e61f0a7
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "9c2e7a1d5b38"
down_revision = "3b9d4e61f0a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("templates", sa.Column("webhook_enabled", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("jobs", sa.Column("webhook", postgresql.JSONB(), nullable=True))
    op.create_table(
        "template_webhook_secrets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("template_id", sa.Uuid(), sa.ForeignKey("templates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(127), nullable=False),
        sa.Column("secret", sa.LargeBinary(), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("credential_id", sa.Uuid(), sa.ForeignKey("credentials.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("created_by", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("template_id", "name"),
    )
    op.create_table(
        "commit_statuses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_template_webhook_secrets_template_id", "template_webhook_secrets", ["template_id"])
    op.create_index("ix_template_webhook_secrets_credential_id", "template_webhook_secrets", ["credential_id"])
    op.create_index("ix_commit_statuses_job_id", "commit_statuses", ["job_id"])
    op.create_index("ix_commit_statuses_status", "commit_statuses", ["status"])
    op.create_index("ix_commit_statuses_next_attempt_at", "commit_statuses", ["next_attempt_at"])


def downgrade() -> None:
    op.drop_table("commit_statuses")
    op.drop_table("template_webhook_secrets")
    op.drop_column("jobs", "webhook")
    op.drop_column("templates", "webhook_enabled")
