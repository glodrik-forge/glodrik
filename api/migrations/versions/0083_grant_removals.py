# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Removals: a user's or group's grant takes the capabilities in removes away on its scope and below; role "removal"
carries nothing else

Revision ID: 5c1a8e3d7b20
Revises: 3b7e2d9f4a18
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "5c1a8e3d7b20"
down_revision = "3b7e2d9f4a18"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("grants", sa.Column("removes", JSONB, nullable=True))
    op.create_check_constraint(
        "grants_removal",
        "grants",
        "(role <> 'removal' OR removes IS NOT NULL) AND "
        "(removes IS NULL OR (grantee_team_id IS NULL AND jsonb_array_length(removes) > 0))",
    )


def downgrade() -> None:
    op.execute("DELETE FROM grants WHERE role = 'removal'")
    op.drop_constraint("grants_removal", "grants")
    op.drop_column("grants", "removes")
