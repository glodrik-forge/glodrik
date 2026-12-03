# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""user groups, members, grants

Revision ID: 2e8b5d71a6c9
Revises: 9d4a6c2e7f13

Groups of users per organization and grants of roles to users or groups on
the organization or one thing in it. See access.py.
"""

from alembic import op
import sqlalchemy as sa


revision = "2e8b5d71a6c9"
down_revision = "9d4a6c2e7f13"
branch_labels = None
depends_on = None

SCOPES = ["team", "folder", "template", "credential", "gateway", "inventory", "project"]
TABLES = {
    "team": "teams",
    "folder": "folders",
    "template": "templates",
    "credential": "credentials",
    "gateway": "gateways",
    "inventory": "inventories",
    "project": "projects",
}


def upgrade() -> None:
    op.create_table(
        "user_groups",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=127), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "name"),
    )
    op.create_index(op.f("ix_user_groups_organization_id"), "user_groups", ["organization_id"])
    op.create_table(
        "user_group_members",
        sa.Column("user_group_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.ForeignKeyConstraint(["user_group_id"], ["user_groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_group_id", "user_id"),
    )
    op.create_index(op.f("ix_user_group_members_user_id"), "user_group_members", ["user_id"])
    op.create_table(
        "grants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("group_id", sa.Uuid(), nullable=True),
        sa.Column("role", sa.String(length=20), nullable=False),
        *[sa.Column(f"{x}_id", sa.Uuid(), nullable=True) for x in SCOPES],
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("num_nonnulls(user_id, group_id) = 1", name="grants_one_principal"),
        sa.CheckConstraint(f"num_nonnulls({', '.join(f'{x}_id' for x in SCOPES)}) <= 1", name="grants_one_scope"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["group_id"], ["user_groups.id"], ondelete="CASCADE"),
        *[sa.ForeignKeyConstraint([f"{x}_id"], [f"{TABLES[x]}.id"], ondelete="CASCADE") for x in SCOPES],
        sa.PrimaryKeyConstraint("id"),
    )
    op.execute(
        "ALTER TABLE grants ADD CONSTRAINT grants_principal_scope_key UNIQUE NULLS NOT DISTINCT "
        f"(user_id, group_id, organization_id, {', '.join(f'{x}_id' for x in SCOPES)})"
    )
    for col in ["organization_id", "user_id", "group_id", *(f"{x}_id" for x in SCOPES)]:
        op.create_index(op.f(f"ix_grants_{col}"), "grants", [col])


def downgrade() -> None:
    op.drop_table("grants")
    op.drop_table("user_group_members")
    op.drop_table("user_groups")
