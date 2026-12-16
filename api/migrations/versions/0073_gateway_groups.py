# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gateway groups, an inventory's gateway, and the members jobs went through

Revision ID: 5c8f2a7e9d14
Revises: 7b2e9c4d1f60
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "5c8f2a7e9d14"
down_revision = "7b2e9c4d1f60"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("gateways", sa.Column("kind", sa.String(20), nullable=False, server_default="gateway"))
    op.alter_column("gateways", "address", existing_type=sa.String(253), nullable=True)
    op.alter_column("gateways", "port", existing_type=sa.Integer(), nullable=True)
    op.create_check_constraint(
        "gateways_kind_fields",
        "gateways",
        "(kind = 'gateway' AND address IS NOT NULL AND port IS NOT NULL)"
        " OR (kind = 'group' AND address IS NULL AND port IS NULL AND via_id IS NULL)",
    )
    op.create_table(
        "gateway_group_members",
        sa.Column("group_id", sa.Uuid(), sa.ForeignKey("gateways.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("gateway_id", sa.Uuid(), sa.ForeignKey("gateways.id", ondelete="RESTRICT"), primary_key=True),
    )
    op.create_index(op.f("ix_gateway_group_members_gateway_id"), "gateway_group_members", ["gateway_id"])
    op.add_column(
        "inventories",
        sa.Column("gateway_id", sa.Uuid(), sa.ForeignKey("gateways.id", ondelete="RESTRICT"), nullable=True),
    )
    op.create_index(op.f("ix_inventories_gateway_id"), "inventories", ["gateway_id"], unique=False)
    op.add_column("jobs", sa.Column("gateway_picks", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "gateway_picks")
    op.drop_index(op.f("ix_inventories_gateway_id"), "inventories")
    op.drop_column("inventories", "gateway_id")
    op.drop_index(op.f("ix_gateway_group_members_gateway_id"), "gateway_group_members")
    op.drop_table("gateway_group_members")
    op.execute("DELETE FROM gateways WHERE kind = 'group'")
    op.drop_constraint("gateways_kind_fields", "gateways")
    op.alter_column("gateways", "port", existing_type=sa.Integer(), nullable=False)
    op.alter_column("gateways", "address", existing_type=sa.String(253), nullable=False)
    op.drop_column("gateways", "kind")
