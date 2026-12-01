# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""dynamic surveys on templates, secret survey answers on jobs

Revision ID: 5c1e9a7d2f40
Revises: 2d7f5b9c3e18

Docs: design/surveys.md.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '5c1e9a7d2f40'
down_revision = '2d7f5b9c3e18'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('templates', sa.Column('survey', postgresql.JSONB(), nullable=True))
    op.add_column('templates', sa.Column('survey_source', sa.Text(), nullable=True))
    op.add_column('jobs', sa.Column('secret_vars', sa.LargeBinary(), nullable=True))
    op.add_column('jobs', sa.Column('secret_var_names', postgresql.JSONB(), nullable=False, server_default='[]'))


def downgrade() -> None:
    op.drop_column('jobs', 'secret_var_names')
    op.drop_column('jobs', 'secret_vars')
    op.drop_column('templates', 'survey_source')
    op.drop_column('templates', 'survey')
