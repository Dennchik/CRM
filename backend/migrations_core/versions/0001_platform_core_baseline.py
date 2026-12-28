"""Initial Platform Core schema.

Revision ID: core_0001
Revises:
Create Date: 2026-12-28
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "core_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = ("platform_core",)
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_organizations"),
        sa.UniqueConstraint("slug", name="uq_organizations_slug"),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=160), nullable=False),
        sa.Column("first_name", sa.String(length=160), nullable=True),
        sa.Column("last_name", sa.String(length=80), nullable=True),
        sa.Column("middle_name", sa.String(length=80), nullable=True),
        sa.Column("gender", sa.String(length=40), nullable=True),
        sa.Column("notification_language", sa.String(length=80), nullable=True),
        sa.Column("avatar_key", sa.String(length=160), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_auth_sessions_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_auth_sessions"),
        sa.UniqueConstraint("token_hash", name="uq_auth_sessions_token_hash"),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"], unique=False)
    op.create_index("ix_auth_sessions_family_id", "auth_sessions", ["family_id"], unique=False)
    op.create_table(
        "memberships",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role_code", sa.String(length=32), server_default=sa.text("'member'"), nullable=False),
        sa.Column("job_title", sa.String(length=160), nullable=True),
        sa.Column("department", sa.String(length=160), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"], name="fk_memberships_tenant_id_organizations", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_memberships_user_id_users", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_memberships"),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_memberships_tenant_user"),
    )
    op.create_index("ix_memberships_user_id", "memberships", ["user_id"], unique=False)
    op.create_table(
        "database_clusters",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("host", sa.String(length=255), nullable=False),
        sa.Column("port", sa.Integer(), server_default="5432", nullable=False),
        sa.Column("ssl_mode", sa.String(length=16), server_default=sa.text("'require'"), nullable=False),
        sa.Column("provisioning_secret_ref", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("port BETWEEN 1 AND 65535", name="ck_database_clusters_port"),
        sa.CheckConstraint("ssl_mode IN ('disable', 'prefer', 'require', 'verify-ca', 'verify-full')", name="ck_database_clusters_ssl_mode"),
        sa.PrimaryKeyConstraint("id", name="pk_database_clusters"),
        sa.UniqueConstraint("code", name="uq_database_clusters_code"),
    )
    op.create_table(
        "tenant_database_placements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("cluster_id", sa.Uuid(), nullable=False),
        sa.Column("database_name", sa.String(length=63), nullable=False),
        sa.Column("secret_ref", sa.String(length=255), nullable=False),
        sa.Column("migration_secret_ref", sa.String(length=255), nullable=False),
        sa.Column("credential_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("placement_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'provisioning'"), nullable=False),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('provisioning', 'ready', 'moving', 'restoring', 'quarantined', 'deleting', 'failed')", name="ck_tenant_database_placements_status"),
        sa.CheckConstraint("credential_version > 0", name="ck_tenant_database_placements_credential_version"),
        sa.CheckConstraint("placement_version > 0", name="ck_tenant_database_placements_placement_version"),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"], name="fk_tenant_database_placements_tenant_id_organizations", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["cluster_id"], ["database_clusters.id"], name="fk_tenant_database_placements_cluster_id_database_clusters", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_database_placements"),
        sa.UniqueConstraint("tenant_id", name="uq_tenant_database_placements_tenant"),
        sa.UniqueConstraint("cluster_id", "database_name", name="uq_tenant_database_placements_cluster_database"),
    )
    op.create_index("ix_tenant_database_placements_status", "tenant_database_placements", ["status"], unique=False)
    op.create_index("ix_tenant_database_placements_cluster", "tenant_database_placements", ["cluster_id", "status"], unique=False)
    op.create_table(
        "platform_audit_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], name="fk_platform_audit_log_actor_id_users", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"], name="fk_platform_audit_log_tenant_id_organizations", ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_platform_audit_log"),
    )
    op.create_index("ix_platform_audit_log_actor_created", "platform_audit_log", ["actor_id", "created_at"], unique=False)
    op.create_index("ix_platform_audit_log_tenant_created", "platform_audit_log", ["tenant_id", "created_at"], unique=False)
    op.create_table(
        "tenant_database_operations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("placement_id", sa.Uuid(), nullable=False),
        sa.Column("operation_type", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'queued'"), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default="8", nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("lease_owner", sa.String(length=120), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("correlation_id", sa.Uuid(), nullable=True),
        sa.Column("requested_by", sa.Uuid(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("operation_type IN ('provision', 'migrate', 'validate', 'backup', 'restore', 'move', 'decommission', 'deactivate_membership')", name="ck_tenant_database_operations_type"),
        sa.CheckConstraint("status IN ('queued', 'running', 'retry', 'succeeded', 'failed', 'cancelled')", name="ck_tenant_database_operations_status"),
        sa.CheckConstraint("attempt_count >= 0", name="ck_tenant_database_operations_attempt_count"),
        sa.CheckConstraint("max_attempts > 0", name="ck_tenant_database_operations_max_attempts"),
        sa.CheckConstraint("jsonb_typeof(payload) = 'object'", name="ck_tenant_database_operations_payload"),
        sa.ForeignKeyConstraint(["tenant_id"], ["organizations.id"], name="fk_tenant_database_operations_tenant_id_organizations", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["placement_id"], ["tenant_database_placements.id"], name="fk_tenant_database_operations_placement_id_tenant_database_placements", ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_database_operations"),
        sa.UniqueConstraint("idempotency_key", name="uq_tenant_database_operations_idempotency"),
    )
    op.create_index("ix_tenant_database_operations_due", "tenant_database_operations", ["status", "available_at", "created_at"], unique=False)
    op.create_index("ix_tenant_database_operations_lease", "tenant_database_operations", ["status", "lease_expires_at"], unique=False)
    op.create_index("ix_tenant_database_operations_tenant_created", "tenant_database_operations", ["tenant_id", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_table("tenant_database_operations")
    op.drop_table("platform_audit_log")
    op.drop_table("tenant_database_placements")
    op.drop_table("database_clusters")
    op.drop_table("memberships")
    op.drop_table("auth_sessions")
    op.drop_table("users")
    op.drop_table("organizations")
