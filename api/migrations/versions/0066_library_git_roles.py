# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library's git sources: several roles, versions from tags (all, or one) or from a branch's commits, and
what each sync found

Revision ID: 4e7a9c2d5b81
Revises: 9d4b2e7c1a63
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB as Json

revision = "4e7a9c2d5b81"
down_revision = "9d4b2e7c1a63"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("library_remote_sources", sa.Column("git_mode", sa.String(10), nullable=False, server_default="tags"))
    op.add_column("library_remote_sources", sa.Column("git_tag", sa.String(128), nullable=True))
    op.add_column("library_remote_sources", sa.Column("git_branch", sa.String(255), nullable=True))
    op.add_column("library_remote_sources", sa.Column("git_seen", Json(), nullable=False, server_default="{}"))
    # The one tag a git source named was its role's version.
    op.execute(
        "UPDATE library_remote_sources SET git_tag = roles->0->>'version', "
        "roles = jsonb_build_array(jsonb_build_object('name', roles->0->>'name')) "
        "WHERE kind = 'git' AND jsonb_array_length(roles) > 0"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE library_remote_sources SET roles = jsonb_build_array(jsonb_build_object("
        "'name', roles->0->>'name', 'version', git_tag)) "
        "WHERE kind = 'git' AND jsonb_array_length(roles) > 0"
    )
    for col in ("git_seen", "git_branch", "git_tag", "git_mode"):
        op.drop_column("library_remote_sources", col)
