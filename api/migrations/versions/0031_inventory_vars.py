# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""an inventory's own variables for "all": the hand-made layer before its sources'

Revision ID: 7c4e2a8f1d95
Revises: 5e8a3c1f7b42

Docs: design/inventory-sources.md (variables: layers in source order).
"""

from alembic import op
import sqlalchemy as sa


revision = '7c4e2a8f1d95'
down_revision = '5e8a3c1f7b42'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('inventories', sa.Column('vars', sa.dialects.postgresql.JSONB(), nullable=False,
                                           server_default='{}'))


def downgrade() -> None:
    op.drop_column('inventories', 'vars')
