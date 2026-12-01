# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""job warnings, playbooks per sync, why a project's sync failed, sync on push

Revision ID: 7e3b9d1f5a82
Revises: 4a7c1e9b2d63

Jobs keep warnings from their worker (LFS files that stayed pointer files). Syncs keep the playbooks
they found, so templates with a branch of their own get that branch's playbooks. Projects keep the short
reason their last sync failed ("Authentication failed (publickey)"), from the worker, and their webhook
secret (encrypted) for sync on push. See docs:
design/projects.md.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '7e3b9d1f5a82'
down_revision = '4a7c1e9b2d63'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('jobs', sa.Column('warnings', postgresql.JSONB(), nullable=False,
                                    server_default=sa.text("'[]'::jsonb")))
    op.alter_column('jobs', 'warnings', server_default=None)
    op.add_column('jobs', sa.Column('project_playbooks', postgresql.JSONB(), nullable=True))
    op.add_column('projects', sa.Column('sync_error', sa.Text(), nullable=True))
    op.add_column('projects', sa.Column('webhook_secret', sa.LargeBinary(), nullable=True))
    op.add_column('projects', sa.Column('webhook_pending', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column('projects', 'webhook_pending', server_default=None)


def downgrade() -> None:
    op.drop_column('projects', 'webhook_pending')
    op.drop_column('projects', 'webhook_secret')
    op.drop_column('projects', 'sync_error')
    op.drop_column('jobs', 'project_playbooks')
    op.drop_column('jobs', 'warnings')
