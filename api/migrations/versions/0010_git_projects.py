# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""git projects, sync jobs, source control credentials

Revision ID: 4a9e2c7d1b36
Revises: 7c1f4b9e2d58

Projects of kind git with URL, branch, credential, the last synced commit and
its playbooks; jobs get a kind ("playbook" or "project_sync"), their project
and the commit they ran. See docs: design/projects.md.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '4a9e2c7d1b36'
down_revision = '7c1f4b9e2d58'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('credentials', sa.Column('has_ssh_key_passphrase', sa.Boolean(), nullable=False,
                                           server_default=sa.false()))
    op.alter_column('credentials', 'has_ssh_key_passphrase', server_default=None)

    op.alter_column('projects', 'path', existing_type=sa.Text(), nullable=True)
    op.add_column('projects', sa.Column('url', sa.Text(), nullable=True))
    op.add_column('projects', sa.Column('branch', sa.String(length=255), nullable=True))
    op.add_column('projects', sa.Column('credential_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('projects_credential_id_fkey', 'projects', 'credentials', ['credential_id'], ['id'],
                          ondelete='RESTRICT')
    op.create_index(op.f('ix_projects_credential_id'), 'projects', ['credential_id'])
    op.add_column('projects', sa.Column('revision', sa.String(length=64), nullable=True))
    op.add_column('projects', sa.Column('playbooks', postgresql.JSONB(), nullable=False,
                                        server_default=sa.text("'[]'::jsonb")))
    op.alter_column('projects', 'playbooks', server_default=None)
    op.add_column('projects', sa.Column('synced_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('projects', sa.Column('sync_job_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('fk_projects_sync_job_id', 'projects', 'jobs', ['sync_job_id'], ['id'],
                          ondelete='SET NULL')
    op.add_column('projects', sa.Column('sync_status', sa.String(length=20), nullable=True))

    op.add_column('jobs', sa.Column('kind', sa.String(length=20), nullable=False, server_default='playbook'))
    op.add_column('jobs', sa.Column('project_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('jobs_project_id_fkey', 'jobs', 'projects', ['project_id'], ['id'], ondelete='SET NULL')
    op.create_index(op.f('ix_jobs_project_id'), 'jobs', ['project_id'])
    op.add_column('jobs', sa.Column('project_revision', sa.String(length=64), nullable=True))
    op.execute("UPDATE jobs SET project_id = t.project_id FROM templates t WHERE jobs.template_id = t.id")


def downgrade() -> None:
    op.drop_column('jobs', 'project_revision')
    op.drop_index(op.f('ix_jobs_project_id'), table_name='jobs')
    op.drop_constraint('jobs_project_id_fkey', 'jobs', type_='foreignkey')
    op.drop_column('jobs', 'project_id')
    op.drop_column('jobs', 'kind')
    op.drop_column('projects', 'sync_status')
    op.drop_constraint('fk_projects_sync_job_id', 'projects', type_='foreignkey')
    op.drop_column('projects', 'sync_job_id')
    op.drop_column('projects', 'synced_at')
    op.drop_column('projects', 'playbooks')
    op.drop_column('projects', 'revision')
    op.drop_index(op.f('ix_projects_credential_id'), table_name='projects')
    op.drop_constraint('projects_credential_id_fkey', 'projects', type_='foreignkey')
    op.drop_column('projects', 'credential_id')
    op.drop_column('projects', 'branch')
    op.drop_column('projects', 'url')
    op.execute("DELETE FROM jobs WHERE kind = 'project_sync'")
    op.alter_column('projects', 'path', existing_type=sa.Text(), nullable=False)
    op.drop_column('credentials', 'has_ssh_key_passphrase')
