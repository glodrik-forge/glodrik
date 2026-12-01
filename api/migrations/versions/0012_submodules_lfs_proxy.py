# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""submodules and Git LFS for projects; proxy and CA credentials

Revision ID: 2e7a4c9f0b13
Revises: 9d3b6f1a2c48

Projects get track_submodules and lfs, and record the submodule commits synced
(as do jobs). Credentials get a URL (kind proxy) and certificates (kind ca);
projects choose a proxy and a CA credential. See docs: design/projects.md.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '2e7a4c9f0b13'
down_revision = '9d3b6f1a2c48'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('credentials', sa.Column('url', sa.String(length=300), nullable=True))
    op.add_column('credentials', sa.Column('certificates', sa.Text(), nullable=True))
    for name in ('track_submodules', 'lfs'):
        op.add_column('projects', sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false()))
        op.alter_column('projects', name, server_default=None)
    for name in ('proxy_credential_id', 'ca_credential_id'):
        op.add_column('projects', sa.Column(name, sa.Uuid(), nullable=True))
        op.create_foreign_key(f'projects_{name}_fkey', 'projects', 'credentials', [name], ['id'], ondelete='RESTRICT')
        op.create_index(op.f(f'ix_projects_{name}'), 'projects', [name])
    for table, name in (('projects', 'submodules'), ('jobs', 'project_submodules')):
        op.add_column(table, sa.Column(name, postgresql.JSONB(), nullable=False,
                                       server_default=sa.text("'[]'::jsonb")))
        op.alter_column(table, name, server_default=None)


def downgrade() -> None:
    op.drop_column('jobs', 'project_submodules')
    op.drop_column('projects', 'submodules')
    for name in ('ca_credential_id', 'proxy_credential_id'):
        op.drop_index(op.f(f'ix_projects_{name}'), table_name='projects')
        op.drop_constraint(f'projects_{name}_fkey', 'projects', type_='foreignkey')
        op.drop_column('projects', name)
    op.drop_column('projects', 'lfs')
    op.drop_column('projects', 'track_submodules')
    op.drop_column('credentials', 'certificates')
    op.drop_column('credentials', 'url')
