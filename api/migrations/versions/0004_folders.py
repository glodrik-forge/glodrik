# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""folders

Revision ID: 3f1c9a7d2b40
Revises: ed87aad1276c
"""

from alembic import op
import sqlalchemy as sa


revision = "3f1c9a7d2b40"
down_revision = "ed87aad1276c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "folders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=127), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["parent_id"], ["folders.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("parent_id", "name", postgresql_nulls_not_distinct=True),
    )
    op.create_index(op.f("ix_folders_parent_id"), "folders", ["parent_id"], unique=False)
    op.add_column("templates", sa.Column("folder_id", sa.Uuid(), nullable=True))
    op.create_index(op.f("ix_templates_folder_id"), "templates", ["folder_id"], unique=False)
    op.create_foreign_key(
        "templates_folder_id_fkey", "templates", "folders", ["folder_id"], ["id"], ondelete="RESTRICT"
    )
    # Template names are unique per folder now, not globally.
    op.drop_constraint("templates_name_key", "templates", type_="unique")
    op.create_unique_constraint(
        "templates_folder_id_name_key", "templates", ["folder_id", "name"], postgresql_nulls_not_distinct=True
    )


def downgrade() -> None:
    op.drop_constraint("templates_folder_id_name_key", "templates", type_="unique")
    op.create_unique_constraint("templates_name_key", "templates", ["name"])
    op.drop_constraint("templates_folder_id_fkey", "templates", type_="foreignkey")
    op.drop_index(op.f("ix_templates_folder_id"), table_name="templates")
    op.drop_column("templates", "folder_id")
    op.drop_index(op.f("ix_folders_parent_id"), table_name="folders")
    op.drop_table("folders")
