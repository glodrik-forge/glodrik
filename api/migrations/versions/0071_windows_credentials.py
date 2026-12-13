# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Machine credentials have a platform and connection settings; a host's port may be left to them

Revision ID: 4e1d7a9b3c58
Revises: 8c3f6b2e9a47
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB as Json

revision = "4e1d7a9b3c58"
down_revision = "8c3f6b2e9a47"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("credentials", sa.Column("platform", sa.String(20), nullable=True))
    op.add_column("credentials", sa.Column("connection", Json(), nullable=True))
    op.add_column(
        "credentials", sa.Column("has_client_certificate", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.alter_column("credentials", "has_client_certificate", server_default=None)
    op.alter_column("credentials", "username", type_=sa.String(255), existing_nullable=False)
    op.execute("UPDATE credentials SET platform = 'unix' WHERE kind = 'ssh'")
    # 22 was the default every host had: as SSH's default it stays the same, and a Windows credential's applies.
    op.alter_column("hosts", "port", existing_type=sa.Integer(), nullable=True)
    op.execute("UPDATE hosts SET port = NULL WHERE port = 22")


def downgrade() -> None:
    op.execute("UPDATE hosts SET port = 22 WHERE port IS NULL")
    op.alter_column("hosts", "port", existing_type=sa.Integer(), nullable=False)
    op.execute("DELETE FROM credentials WHERE length(username) > 63")
    op.alter_column("credentials", "username", type_=sa.String(63), existing_nullable=False)
    op.drop_column("credentials", "has_client_certificate")
    op.drop_column("credentials", "connection")
    op.drop_column("credentials", "platform")
