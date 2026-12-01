# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""the audit log: append-only, entries hash-chained (audit.py)

Revision ID: 8b6e2d4a1c73
Revises: 5d1f8b3e7a92

The table refuses UPDATE, DELETE and TRUNCATE through triggers, also for the API's own role. Whoever owns
the table can still drop the triggers; the hash chain makes that visible (audit.verify).
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = '8b6e2d4a1c73'
down_revision = '5d1f8b3e7a92'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'audit_log',
        sa.Column('id', sa.BigInteger(), autoincrement=True, primary_key=True),  # audit_log_id_seq
        sa.Column('time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('actor_type', sa.String(20), nullable=False),
        sa.Column('actor_id', sa.Uuid(), nullable=True),
        sa.Column('actor_name', sa.String(255), nullable=False),
        sa.Column('source', sa.String(64), nullable=True),
        sa.Column('forwarded_for', sa.String(255), nullable=True),
        sa.Column('user_agent', sa.String(255), nullable=True),
        sa.Column('request_id', sa.String(64), nullable=True),
        sa.Column('action', sa.String(63), nullable=False),
        sa.Column('object_type', sa.String(31), nullable=False),
        sa.Column('object_id', sa.String(63), nullable=True),
        sa.Column('object_name', sa.String(255), nullable=False),
        sa.Column('parent_type', sa.String(31), nullable=True),
        sa.Column('parent_id', sa.String(63), nullable=True),
        sa.Column('organization_id', sa.Uuid(), nullable=True),
        sa.Column('team_id', sa.Uuid(), nullable=True),
        sa.Column('changes', postgresql.JSONB(), nullable=False),
        sa.Column('prev_hash', sa.String(64), nullable=False),
        sa.Column('hash', sa.String(64), nullable=False),
    )
    op.create_index('ix_audit_log_time', 'audit_log', ['time'])
    op.create_index('ix_audit_log_actor_id', 'audit_log', ['actor_id'])
    op.create_index('ix_audit_log_action', 'audit_log', ['action'])
    op.create_index('ix_audit_log_organization_id', 'audit_log', ['organization_id'])
    op.create_index('ix_audit_log_object', 'audit_log', ['object_type', 'object_id'])
    op.create_index('ix_audit_log_parent', 'audit_log', ['parent_type', 'parent_id'])
    op.execute("""
CREATE FUNCTION audit_log_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'the audit log is append-only' USING ERRCODE = 'insufficient_privilege';
END $$;
CREATE TRIGGER audit_log_no_change BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_append_only();
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM PUBLIC;
""")


def downgrade() -> None:
    op.execute("DROP TABLE audit_log")
    op.execute("DROP FUNCTION audit_log_append_only()")
