# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Prompt on launch: what a launch may choose instead of a template's, a schedule's choices, and a limit on every
template

Revision ID: 7c3e1a9f4d26
Revises: 4e7a9c2d5b81
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB as Json

revision = "7c3e1a9f4d26"
down_revision = "4e7a9c2d5b81"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("templates", sa.Column("prompts", Json(), nullable=False, server_default="[]"))
    op.add_column("schedules", sa.Column("choices", Json(), nullable=False, server_default="{}"))
    # No limit ran on every host.
    op.execute('UPDATE templates SET "limit" = \'all\' WHERE "limit" IS NULL OR btrim("limit") = \'\'')
    op.alter_column("templates", "limit", nullable=False)
    op.execute('UPDATE schedules SET "limit" = NULL WHERE btrim("limit") = \'\'')
    # A schedule's limit and extra variables applied without a prompt: their templates prompt for them now.
    for prompt, changed in (
        ("limit", 's."limit" IS NOT NULL'),
        ("extra_vars", "s.extra_vars <> '{}'::jsonb"),
    ):
        op.execute(
            f"UPDATE templates t SET prompts = t.prompts || '[\"{prompt}\"]'::jsonb "
            f"WHERE EXISTS (SELECT 1 FROM schedules s WHERE s.template_id = t.id AND {changed})"
        )


def downgrade() -> None:
    op.alter_column("templates", "limit", nullable=True)
    op.drop_column("schedules", "choices")
    op.drop_column("templates", "prompts")
