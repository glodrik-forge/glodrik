# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Host requests: templates' switch, authentication, CA, certificate rules and reported address; hosts' tokens; jobs' host request

Revision ID: 7d3f9a2c6e14
Revises: 4e8b1c7a2f90
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "7d3f9a2c6e14"
down_revision = "4e8b1c7a2f90"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "templates", sa.Column("host_requests_enabled", sa.Boolean(), server_default=sa.false(), nullable=False)
    )
    op.add_column("templates", sa.Column("host_request_auth", sa.String(20), server_default="token", nullable=False))
    op.add_column(
        "templates",
        sa.Column("host_request_ca_id", sa.Uuid(), sa.ForeignKey("credentials.id", ondelete="RESTRICT"), nullable=True),
    )
    op.create_index("ix_templates_host_request_ca_id", "templates", ["host_request_ca_id"])
    op.add_column(
        "templates",
        sa.Column(
            "host_request_match",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("""'[{"field": "san_dns", "value": "{{ inventory_hostname }}"}]'::jsonb"""),
        ),
    )
    op.add_column(
        "templates",
        sa.Column("host_request_reported_address", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("hosts", sa.Column("request_token", sa.LargeBinary(), nullable=True))
    op.add_column("jobs", sa.Column("host_request", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "host_request")
    op.drop_column("hosts", "request_token")
    op.drop_column("templates", "host_request_reported_address")
    op.drop_column("templates", "host_request_match")
    op.drop_index("ix_templates_host_request_ca_id", table_name="templates")
    op.drop_column("templates", "host_request_ca_id")
    op.drop_column("templates", "host_request_auth")
    op.drop_column("templates", "host_requests_enabled")
