# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""collections and roles from requirements files, Galaxy servers per organization

Revision ID: 8f2d5b1c6e40
Revises: 3c8e2a7f4d19

Projects install requirements by default and keep the last sync's content
commit; jobs record theirs. Credentials of kind galaxy get an auth URL;
organizations an ordered list of Galaxy credentials. See docs:
design/projects.md.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '8f2d5b1c6e40'
down_revision = '3c8e2a7f4d19'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('organizations', sa.Column('galaxy_credential_ids', postgresql.JSONB(), nullable=False,
                                             server_default=sa.text("'[]'::jsonb")))
    op.alter_column('organizations', 'galaxy_credential_ids', server_default=None)
    op.add_column('credentials', sa.Column('auth_url', sa.String(length=300), nullable=True))
    op.add_column('projects', sa.Column('install_requirements', sa.Boolean(), nullable=False,
                                        server_default=sa.true()))
    op.alter_column('projects', 'install_requirements', server_default=None)
    op.add_column('projects', sa.Column('content_revision', sa.String(length=64), nullable=True))
    op.add_column('jobs', sa.Column('project_content_revision', sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column('jobs', 'project_content_revision')
    op.drop_column('projects', 'content_revision')
    op.drop_column('projects', 'install_requirements')
    op.drop_column('credentials', 'auth_url')
    op.drop_column('organizations', 'galaxy_credential_ids')
