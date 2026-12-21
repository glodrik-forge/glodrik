# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run options of templates and jobs: tags, check and diff mode, verbosity, forks, start at task, force handlers, become

Revision ID: 7e71c652ea2b
Revises: 5c8f2a7e9d14
"""

import sqlalchemy as sa
from alembic import op

revision = "7e71c652ea2b"
down_revision = "5c8f2a7e9d14"
branch_labels = None
depends_on = None

COLUMNS = (
    ("job_tags", sa.Text(), ""),
    ("skip_tags", sa.Text(), ""),
    ("check_mode", sa.Boolean(), sa.false()),
    ("diff_mode", sa.Boolean(), sa.false()),
    ("verbosity", sa.Integer(), "0"),
    ("forks", sa.Integer(), "0"),
    ("start_at_task", sa.Text(), ""),
    ("force_handlers", sa.Boolean(), sa.false()),
    ("become", sa.Boolean(), sa.false()),
)


def upgrade() -> None:
    for table in ("templates", "jobs"):
        for name, type_, default in COLUMNS:
            op.add_column(table, sa.Column(name, type_, nullable=False, server_default=default))


def downgrade() -> None:
    for table in ("templates", "jobs"):
        for name, _, _ in COLUMNS:
            op.drop_column(table, name)
