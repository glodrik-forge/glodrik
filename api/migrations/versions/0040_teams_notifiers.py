# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Teams notifiers: the webhook URL (encrypted) and its host; the credential is optional (Teams: an Entra app).

Revision ID: 6d2f9b4e1a37
Revises: 4c8e1a7d2f05
"""

import sqlalchemy as sa
from alembic import op

revision = "6d2f9b4e1a37"
down_revision = "4c8e1a7d2f05"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("notifiers", sa.Column("secret", sa.LargeBinary(), nullable=True))
    op.add_column("notifiers", sa.Column("webhook_host", sa.String(253), nullable=True))
    op.alter_column("notifiers", "credential_id", nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM notifiers WHERE kind <> 'email'")
    op.alter_column("notifiers", "credential_id", nullable=False)
    op.drop_column("notifiers", "webhook_host")
    op.drop_column("notifiers", "secret")
