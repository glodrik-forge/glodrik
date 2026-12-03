# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Free names: credentials, gateways, environments, inventories, their sources, projects, webhook secrets and
notifiers are named like templates, up to 127 characters (docs: design/ui-cli-and-tui.md, Names).

Revision ID: 3b6e8d1f0a27
Revises: 7c3a9e5d1b84
"""

import sqlalchemy as sa
from alembic import op

revision = "3b6e8d1f0a27"
down_revision = "7c3a9e5d1b84"
branch_labels = None
depends_on = None

TABLES = (
    "credentials",
    "gateways",
    "execution_environments",
    "inventories",
    "inventory_sources",
    "projects",
    "project_webhook_secrets",
    "notifiers",
)


def _alter(length: int, before: int) -> None:
    # stats.inventories reads inventories.name: kept as it is (its organization filter) around the change.
    view = op.get_bind().execute(sa.text("SELECT pg_get_viewdef('stats.inventories'::regclass, true)")).scalar()
    op.execute("DROP VIEW stats.inventories")
    for table in TABLES:
        op.alter_column(
            table, "name", type_=sa.String(length), existing_type=sa.String(before), existing_nullable=False
        )
    op.execute(f"CREATE VIEW stats.inventories AS {view}")
    op.execute("GRANT SELECT ON stats.inventories TO glodrik_stats")


def upgrade() -> None:
    _alter(127, 63)


def downgrade() -> None:
    _alter(63, 127)
