# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""strict scope per template, and the scope a job ran with

Revision ID: 8e2c4f6a1b37
Revises: 5a1d7e3c9b62

Docs: design/credentials-and-jump-hosts.md (Scope). By default a job may connect to every host of its inventory
and to hosts added at run time, on demand; with strict scope only to the hosts its plays match and the declared
delegates. Jobs before connections on demand ran with what strict scope is now.
"""

from alembic import op
import sqlalchemy as sa


revision = '8e2c4f6a1b37'
down_revision = '5a1d7e3c9b62'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('templates', sa.Column('strict_scope', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('jobs', sa.Column('strict_scope', sa.Boolean(), nullable=True))
    op.execute("UPDATE jobs SET strict_scope = true WHERE kind = 'playbook'")


def downgrade() -> None:
    op.drop_column('jobs', 'strict_scope')
    op.drop_column('templates', 'strict_scope')
