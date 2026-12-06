# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library's namespace icons: uploaded or copied by syncs

Revision ID: 3c9e5a1f7b20
Revises: 8b3f1d6e2a47
"""

import sqlalchemy as sa
from alembic import op

revision = "3c9e5a1f7b20"
down_revision = "8b3f1d6e2a47"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("library_namespaces", sa.Column("avatar", sa.LargeBinary(), nullable=True))
    op.add_column("library_namespaces", sa.Column("avatar_type", sa.String(32), nullable=True))
    op.add_column("library_namespaces", sa.Column("avatar_sha256", sa.String(64), nullable=True))
    op.add_column("library_namespaces", sa.Column("avatar_source", sa.String(10), nullable=True))


def downgrade() -> None:
    for column in ("avatar_source", "avatar_sha256", "avatar_type", "avatar"):
        op.drop_column("library_namespaces", column)
