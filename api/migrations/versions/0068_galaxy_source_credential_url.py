# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A Galaxy remote source with a credential syncs from the credential's server: no URL of its own

Revision ID: 2d8f5b1c6e93
Revises: 7c3e1a9f4d26
"""

from alembic import op

revision = "2d8f5b1c6e93"
down_revision = "7c3e1a9f4d26"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE library_remote_sources SET url = '' WHERE kind = 'galaxy' AND credential_id IS NOT NULL")


def downgrade() -> None:
    op.execute(
        "UPDATE library_remote_sources s SET url = c.url FROM credentials c "
        "WHERE s.kind = 'galaxy' AND s.credential_id = c.id AND s.url = ''"
    )
