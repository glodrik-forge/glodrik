# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The schema as the models have it (alembic check): execution environments' foreign keys restrict deleting, as every
owner's; indexes on the foreign keys of reporting tokens.

Revision ID: 2c8d5a1f9e64
Revises: 9b4e6f2a7c31
"""

from alembic import op

revision = "2c8d5a1f9e64"
down_revision = "9b4e6f2a7c31"
branch_labels = None
depends_on = None

TABLE = "execution_environments"
KEYS = {"organization_id": "organizations", "team_id": "teams", "registry_credential_id": "credentials"}


def _foreign_keys(ondelete: str | None) -> None:
    for column, target in KEYS.items():
        name = f"{TABLE}_{column}_fkey"
        op.drop_constraint(name, TABLE, type_="foreignkey")
        op.create_foreign_key(name, TABLE, target, [column], ["id"], ondelete=ondelete)


def upgrade() -> None:
    _foreign_keys("RESTRICT")
    op.create_index("ix_jobs_report_token_id", "jobs", ["report_token_id"])
    op.create_index("ix_report_tokens_team_id", "report_tokens", ["team_id"])


def downgrade() -> None:
    op.drop_index("ix_report_tokens_team_id", "report_tokens")
    op.drop_index("ix_jobs_report_token_id", "jobs")
    _foreign_keys(None)
