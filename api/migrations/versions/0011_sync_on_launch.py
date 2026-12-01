# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""update on launch and a branch per template

Revision ID: 9d3b6f1a2c48
Revises: 4a9e2c7d1b36

Projects can sync before every launch (with a cache time) and allow templates a
branch of their own; jobs record the branch they used and the sync they waited
for. See docs: design/projects.md.
"""

from alembic import op
import sqlalchemy as sa


revision = '9d3b6f1a2c48'
down_revision = '4a9e2c7d1b36'
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name, type_, default in (('update_on_launch', sa.Boolean(), sa.false()),
                                 ('update_cache_seconds', sa.Integer(), sa.text('0')),
                                 ('allow_branch_override', sa.Boolean(), sa.false())):
        op.add_column('projects', sa.Column(name, type_, nullable=False, server_default=default))
        op.alter_column('projects', name, server_default=None)
    op.add_column('templates', sa.Column('branch', sa.String(length=255), nullable=True))
    op.add_column('jobs', sa.Column('project_branch', sa.String(length=255), nullable=True))
    op.add_column('jobs', sa.Column('sync_job_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('jobs_sync_job_id_fkey', 'jobs', 'jobs', ['sync_job_id'], ['id'], ondelete='SET NULL')
    op.create_index(op.f('ix_jobs_sync_job_id'), 'jobs', ['sync_job_id'])
    # The branch past syncs fetched: the project's at the time, which is the best guess.
    op.execute("UPDATE jobs SET project_branch = p.branch FROM projects p "
               "WHERE jobs.project_id = p.id AND jobs.project_revision IS NOT NULL")


def downgrade() -> None:
    op.drop_index(op.f('ix_jobs_sync_job_id'), table_name='jobs')
    op.drop_constraint('jobs_sync_job_id_fkey', 'jobs', type_='foreignkey')
    op.drop_column('jobs', 'sync_job_id')
    op.drop_column('jobs', 'project_branch')
    op.drop_column('templates', 'branch')
    for name in ('allow_branch_override', 'update_cache_seconds', 'update_on_launch'):
        op.drop_column('projects', name)
