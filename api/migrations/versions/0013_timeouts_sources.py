# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""timeouts for syncs and jobs; where workers copy a project's clone from

Revision ID: 6b1f8d3e5a27
Revises: 2e7a4c9f0b13

Projects get a sync timeout (default 300 s), templates a job timeout (default
none); jobs record theirs, and syncs the source other workers copy the clone
from. See docs: design/projects.md.
"""

from alembic import op
import sqlalchemy as sa


revision = '6b1f8d3e5a27'
down_revision = '2e7a4c9f0b13'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('projects', sa.Column('sync_timeout_seconds', sa.Integer(), nullable=False,
                                        server_default=sa.text('300')))
    op.alter_column('projects', 'sync_timeout_seconds', server_default=None)
    op.add_column('templates', sa.Column('timeout_seconds', sa.Integer(), nullable=False,
                                         server_default=sa.text('0')))
    op.alter_column('templates', 'timeout_seconds', server_default=None)
    op.add_column('jobs', sa.Column('timeout_seconds', sa.Integer(), nullable=False, server_default=sa.text('0')))
    op.add_column('jobs', sa.Column('project_source', sa.String(length=1024), nullable=True))


def downgrade() -> None:
    op.drop_column('jobs', 'project_source')
    op.drop_column('jobs', 'timeout_seconds')
    op.drop_column('templates', 'timeout_seconds')
    op.drop_column('projects', 'sync_timeout_seconds')
