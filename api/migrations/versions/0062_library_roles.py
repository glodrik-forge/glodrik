# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library's roles: a collection's row is a collection or a role (kind), unique per namespace and kind;
remote sources name the roles to sync

Revision ID: 8b3f1d6e2a47
Revises: 5d8e2a7c9f13
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB as Json

revision = "8b3f1d6e2a47"
down_revision = "5d8e2a7c9f13"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("library_collections", sa.Column("kind", sa.String(10), nullable=False, server_default="collection"))
    op.drop_constraint("library_collections_namespace_id_name_key", "library_collections", type_="unique")
    op.create_unique_constraint(
        "library_collections_namespace_id_kind_name_key", "library_collections", ["namespace_id", "kind", "name"]
    )
    op.add_column("library_remote_sources", sa.Column("roles", Json(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("library_remote_sources", "roles")
    op.execute("DELETE FROM library_collections WHERE kind = 'role'")
    op.drop_constraint("library_collections_namespace_id_kind_name_key", "library_collections", type_="unique")
    op.create_unique_constraint(
        "library_collections_namespace_id_name_key", "library_collections", ["namespace_id", "name"]
    )
    op.drop_column("library_collections", "kind")
