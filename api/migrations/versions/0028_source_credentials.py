# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""credential kinds for inventory sources: netbox and environment

Revision ID: 9d2f5b7e3a61
Revises: 6c3e1a9d4b28

Docs: design/inventory-sources.md, "Credentials for plugins". A netbox credential is a URL and a token (the
password); an environment credential lists its entries here, their values are in the encrypted secret.
"""

from alembic import op
import sqlalchemy as sa


revision = '9d2f5b7e3a61'
down_revision = '6c3e1a9d4b28'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('credentials', sa.Column('environment', sa.dialects.postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.execute("DELETE FROM inventory_source_credentials")
    op.execute("DELETE FROM credentials WHERE kind IN ('netbox', 'environment')")
    op.drop_column('credentials', 'environment')
