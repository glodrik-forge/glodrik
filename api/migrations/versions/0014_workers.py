# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""workers, their copies of projects, and jobs dispatched to them

Revision ID: 3c8e2a7f4d19
Revises: 6b1f8d3e5a27

Workers register with a heartbeat; copying workers report the state of their
copy of each project; the API assigns jobs to workers. See docs:
design/workers.md.
"""

from alembic import op
import sqlalchemy as sa


revision = '3c8e2a7f4d19'
down_revision = '6b1f8d3e5a27'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'workers',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('name', sa.String(length=127), nullable=False, unique=True),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('source', sa.String(length=1024), nullable=True),
        sa.Column('version', sa.String(length=63), nullable=True),
        sa.Column('running', sa.Integer(), nullable=False),
        sa.Column('state', sa.String(length=20), nullable=False),
        sa.Column('down_reason', sa.Text(), nullable=True),
        sa.Column('self_heal', sa.Boolean(), nullable=False),
        sa.Column('self_heal_minutes', sa.Integer(), nullable=False),
        sa.Column('resync_requested_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('registered_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        'worker_copies',
        sa.Column('worker_id', sa.Uuid(), sa.ForeignKey('workers.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('project_id', sa.Uuid(), sa.ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('source', sa.String(length=1024), nullable=True),
        sa.Column('as_of', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(op.f('ix_worker_copies_project_id'), 'worker_copies', ['project_id'])
    op.add_column('jobs', sa.Column('assigned_worker', sa.String(length=127), nullable=True))
    op.add_column('jobs', sa.Column('assigned_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('jobs', sa.Column('pending_reason', sa.Text(), nullable=True))
    op.create_index(op.f('ix_jobs_assigned_worker'), 'jobs', ['assigned_worker'])


def downgrade() -> None:
    op.drop_index(op.f('ix_jobs_assigned_worker'), table_name='jobs')
    op.drop_column('jobs', 'pending_reason')
    op.drop_column('jobs', 'assigned_at')
    op.drop_column('jobs', 'assigned_worker')
    op.drop_index(op.f('ix_worker_copies_project_id'), table_name='worker_copies')
    op.drop_table('worker_copies')
    op.drop_table('workers')
