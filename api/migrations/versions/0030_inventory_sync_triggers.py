# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""inventory sync triggers: the syncs a launch waits for, and a sync again after a new project commit

Revision ID: 5e8a3c1f7b42
Revises: 2b7d4f9a6c13

Docs: design/inventory-sources.md (update on launch, sync after the project).
"""

from alembic import op
import sqlalchemy as sa


revision = '5e8a3c1f7b42'
down_revision = '2b7d4f9a6c13'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'job_inventory_syncs',
        sa.Column('job_id', sa.Uuid(), sa.ForeignKey('jobs.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('sync_job_id', sa.Uuid(), sa.ForeignKey('jobs.id', ondelete='CASCADE'), primary_key=True,
                  index=True),
    )
    op.add_column('inventory_sources',
                  sa.Column('sync_again', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('inventory_sources', 'sync_again')
    op.drop_table('job_inventory_syncs')
