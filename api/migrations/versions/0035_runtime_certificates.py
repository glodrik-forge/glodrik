# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""how many gateway certificates a job got for hosts added at run time

Revision ID: 2d7f5b9c3e18
Revises: 8e2c4f6a1b37

Docs: design/credentials-and-jump-hosts.md (Scope). A host the playbook adds behind a gateway gets a
certificate of its own while the job runs; the API counts them to cap them per job.
"""

from alembic import op
import sqlalchemy as sa


revision = "2d7f5b9c3e18"
down_revision = "8e2c4f6a1b37"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("runtime_certificates", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("jobs", "runtime_certificates")
