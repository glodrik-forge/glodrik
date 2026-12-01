# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""users, sessions, who launched a job

Revision ID: 5b7d3e19c4a2
Revises: 8c2e5f0a91d7

Replaces the static admin token. The first admin is created with
`python -m glodrik_api ensure-admin`. stats.jobs gains launched_by.
"""

from alembic import op
import sqlalchemy as sa


revision = '5b7d3e19c4a2'
down_revision = '8c2e5f0a91d7'
branch_labels = None
depends_on = None

# CREATE OR REPLACE VIEW can only add columns at the end.
VIEW = '''CREATE OR REPLACE VIEW stats.jobs AS
SELECT j.id, j.template_id, j.template_name, j.inventory_id, j.status, j.rc, j.worker,
       j.created_at, j.started_at, j.finished_at,
       extract(epoch FROM j.finished_at - j.started_at)::float AS duration,
       jsonb_array_length(j.scope) AS hosts,
       j.summarized_at IS NOT NULL AS summarized,
       j.output_deleted_at IS NOT NULL AS output_deleted{extra}
FROM jobs j'''


def upgrade() -> None:
    op.create_table(
        'users',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('username', sa.String(length=63), nullable=False),
        sa.Column('name', sa.String(length=127), nullable=False),
        sa.Column('email', sa.String(length=254), nullable=False),
        sa.Column('password_hash', sa.Text(), nullable=False),
        sa.Column('is_admin', sa.Boolean(), nullable=False),
        sa.Column('disabled', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('username'),
    )
    op.create_table(
        'user_sessions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
    )
    op.create_index(op.f('ix_user_sessions_user_id'), 'user_sessions', ['user_id'], unique=False)
    op.create_index(op.f('ix_user_sessions_expires_at'), 'user_sessions', ['expires_at'], unique=False)
    op.add_column('jobs', sa.Column('launched_by_id', sa.Uuid(), nullable=True))
    op.add_column('jobs', sa.Column('launched_by', sa.String(length=63), nullable=True))
    op.create_index(op.f('ix_jobs_launched_by_id'), 'jobs', ['launched_by_id'], unique=False)
    op.create_foreign_key('jobs_launched_by_id_fkey', 'jobs', 'users', ['launched_by_id'], ['id'],
                          ondelete='SET NULL')
    op.execute(VIEW.format(extra=",\n       j.launched_by"))


def downgrade() -> None:
    op.execute('DROP VIEW stats.jobs')  # dropping a column needs a new view
    op.execute(VIEW.replace('OR REPLACE ', '').format(extra=''))
    op.execute('GRANT SELECT ON stats.jobs TO glodrik_stats')
    op.drop_constraint('jobs_launched_by_id_fkey', 'jobs', type_='foreignkey')
    op.drop_index(op.f('ix_jobs_launched_by_id'), table_name='jobs')
    op.drop_column('jobs', 'launched_by')
    op.drop_column('jobs', 'launched_by_id')
    op.drop_table('user_sessions')
    op.drop_table('users')
