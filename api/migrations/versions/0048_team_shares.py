# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sharing with a team (docs: design/folders-and-permissions.md, "Sharing"): a grant's principal may be a team,
which then may use the scope (role "use" only) in its own objects.

Revision ID: 9e1f4a7c2b56
Revises: 4d8b2f6a9c35
"""

import sqlalchemy as sa
from alembic import op

revision = "9e1f4a7c2b56"
down_revision = "4d8b2f6a9c35"
branch_labels = None
depends_on = None

SCOPES = (
    "team_id, folder_id, template_id, credential_id, gateway_id, inventory_id, project_id, execution_environment_id"
)


def upgrade() -> None:
    op.add_column("grants", sa.Column("grantee_team_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "grants_grantee_team_id_fkey", "grants", "teams", ["grantee_team_id"], ["id"], ondelete="CASCADE"
    )
    op.create_index("ix_grants_grantee_team_id", "grants", ["grantee_team_id"])
    op.execute("ALTER TABLE grants DROP CONSTRAINT grants_one_principal")
    op.execute(
        "ALTER TABLE grants ADD CONSTRAINT grants_one_principal "
        "CHECK (num_nonnulls(user_id, group_id, grantee_team_id) = 1)"
    )
    op.execute("ALTER TABLE grants ADD CONSTRAINT grants_team_use_only CHECK (grantee_team_id IS NULL OR role = 'use')")
    op.execute("ALTER TABLE grants DROP CONSTRAINT grants_principal_scope_key")
    op.execute(
        "ALTER TABLE grants ADD CONSTRAINT grants_principal_scope_key UNIQUE NULLS NOT DISTINCT "
        f"(user_id, group_id, grantee_team_id, organization_id, {SCOPES})"
    )


def downgrade() -> None:
    op.execute("DELETE FROM grants WHERE grantee_team_id IS NOT NULL")
    op.execute("ALTER TABLE grants DROP CONSTRAINT grants_principal_scope_key")
    op.execute(
        "ALTER TABLE grants ADD CONSTRAINT grants_principal_scope_key UNIQUE NULLS NOT DISTINCT "
        f"(user_id, group_id, organization_id, {SCOPES})"
    )
    op.execute("ALTER TABLE grants DROP CONSTRAINT grants_team_use_only")
    op.execute("ALTER TABLE grants DROP CONSTRAINT grants_one_principal")
    op.execute("ALTER TABLE grants ADD CONSTRAINT grants_one_principal CHECK (num_nonnulls(user_id, group_id) = 1)")
    op.drop_index("ix_grants_grantee_team_id", "grants")
    op.drop_column("grants", "grantee_team_id")
