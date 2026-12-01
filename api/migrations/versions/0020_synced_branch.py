# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""the branch of a project's last successful sync

Revision ID: 7c3d9e1f5a20
Revises: 2b6e8f4a9c17

Without a branch set, a project syncs the repository's default branch; the sync reports which one it
found, so lists show the branch's name. Filled by the next sync.
"""

from alembic import op
import sqlalchemy as sa


revision = '7c3d9e1f5a20'
down_revision = '2b6e8f4a9c17'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('projects', sa.Column('synced_branch', sa.String(255), nullable=True))
    op.execute("UPDATE projects SET synced_branch = branch WHERE revision IS NOT NULL AND branch IS NOT NULL")


def downgrade() -> None:
    op.drop_column('projects', 'synced_branch')
