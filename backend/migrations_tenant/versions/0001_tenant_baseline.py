"""Tenant platform baseline: shared tenant infrastructure only.

Revision ID: tenant_0001
Revises:
Create Date: 2026-12-28

Product-owned CRM, Tasks and Warehouse tables are intentionally kept in
separate revisions. This revision is an immutable snapshot; it never reads
TenantBase.metadata at runtime.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "tenant_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = ("tenant_platform",)
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Physical database ownership marker. Runtime credentials cannot mutate it.
    op.create_table(
        "tenant_database_identity",
        sa.Column("singleton_id", sa.SmallInteger(), server_default="1", nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("placement_id", sa.Uuid(), nullable=False),
        sa.Column("database_instance_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("singleton_id = 1", name="ck_tenant_database_identity_singleton"),
        sa.PrimaryKeyConstraint("singleton_id", name="pk_tenant_database_identity"),
        sa.UniqueConstraint("tenant_id", name="uq_tenant_database_identity_tenant"),
        sa.UniqueConstraint("placement_id", name="uq_tenant_database_identity_placement"),
        sa.UniqueConstraint("database_instance_id", name="uq_tenant_database_identity_instance"),
    )

    # Tenant audit and event transport.
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_audit_log"),
    )
    op.create_index("ix_audit_log_tenant_id_created_at", "audit_log", ["tenant_id", "created_at"], unique=False)

    op.create_table(
        "outbox_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=160), nullable=False),
        sa.Column("schema_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("producer", sa.String(length=64), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=True),
        sa.Column("causation_id", sa.Uuid(), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("schema_version > 0", name="ck_outbox_events_ck_outbox_events_schema_version"),
        sa.CheckConstraint("jsonb_typeof(payload) = 'object'", name="ck_outbox_events_ck_outbox_events_payload_object"),
        sa.PrimaryKeyConstraint("id", name="pk_outbox_events"),
    )
    op.create_index("ix_outbox_events_pending", "outbox_events", ["created_at", "id"], unique=False, postgresql_where=sa.text("dispatched_at IS NULL"))
    op.create_index("ix_outbox_events_tenant_occurred", "outbox_events", ["tenant_id", "occurred_at"], unique=False)

    op.create_table(
        "event_deliveries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("consumer_code", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'pending'"), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("replay_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.String(length=100), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('pending', 'processing', 'delivered', 'dead')", name="ck_event_deliveries_ck_event_deliveries_status"),
        sa.CheckConstraint("attempts >= 0", name="ck_event_deliveries_ck_event_deliveries_attempts"),
        sa.CheckConstraint("replay_count >= 0", name="ck_event_deliveries_ck_event_deliveries_replay_count"),
        sa.ForeignKeyConstraint(["event_id"], ["outbox_events.id"], name="fk_event_deliveries_event_id_outbox_events", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_event_deliveries"),
        sa.UniqueConstraint("consumer_code", "event_id", name="uq_event_deliveries_consumer_event"),
    )
    op.create_index("ix_event_deliveries_due", "event_deliveries", ["status", "available_at", "created_at"], unique=False)
    op.create_index("ix_event_deliveries_lease", "event_deliveries", ["status", "locked_at"], unique=False)

    op.create_table(
        "event_delivery_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("delivery_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("replay_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error_type", sa.String(length=200), nullable=True),
        sa.CheckConstraint("outcome IN ('delivered', 'duplicate', 'retry', 'dead', 'lease_expired')", name="ck_event_delivery_attempts_ck_event_delivery_attempts_outcome"),
        sa.CheckConstraint("attempt_no > 0", name="ck_event_delivery_attempts_ck_event_delivery_attempts_attempt_no"),
        sa.ForeignKeyConstraint(["delivery_id"], ["event_deliveries.id"], name="fk_event_delivery_attempts_delivery_id_event_deliveries", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_event_delivery_attempts"),
        sa.UniqueConstraint("delivery_id", "replay_count", "attempt_no", name="uq_event_delivery_attempts_delivery_cycle_attempt"),
    )
    op.create_index("ix_event_delivery_attempts_finished_at", "event_delivery_attempts", ["finished_at"], unique=False)

    op.create_table(
        "inbox_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("consumer_code", sa.String(length=100), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["outbox_events.id"], name="fk_inbox_messages_event_id_outbox_events", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_inbox_messages"),
        sa.UniqueConstraint("consumer_code", "event_id", name="uq_inbox_messages_consumer_event"),
    )
    op.create_index("ix_inbox_messages_processed_at", "inbox_messages", ["processed_at"], unique=False)

    # Tenant-local records preserving assignments after membership deactivation.
    op.create_table(
        "membership_deactivation_notices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("membership_user_id", sa.Uuid(), nullable=False),
        sa.Column("member_name", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'open'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('open', 'resolved')", name="ck_membership_deactivation_notices_ck_membership_deactivation_notice_status"),
        sa.PrimaryKeyConstraint("id", name="pk_membership_deactivation_notices"),
        sa.UniqueConstraint("tenant_id", "membership_user_id", name="uq_membership_deactivation_notice_membership"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_membership_deactivation_notice_tenant_id"),
    )
    op.create_index("ix_membership_deactivation_notices_tenant_status", "membership_deactivation_notices", ["tenant_id", "status"], unique=False)

    op.create_table(
        "membership_deactivation_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("notice_id", sa.Uuid(), nullable=False),
        sa.Column("assignment_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=True),
        sa.Column("entity_title", sa.String(length=500), nullable=False),
        sa.Column("is_processed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("new_assignee_id", sa.Uuid(), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("assignment_type IN ('deal_owner', 'deal_participant', 'task_owner', 'task_participant')", name="ck_membership_deactivation_assignments_ck_membership_deactivation_assignment_type"),
        sa.ForeignKeyConstraint(["tenant_id", "notice_id"], ["membership_deactivation_notices.tenant_id", "membership_deactivation_notices.id"], name="fk_membership_deactivation_assignment_notice", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_membership_deactivation_assignments"),
        sa.UniqueConstraint("notice_id", "assignment_type", "entity_id", "role", name="uq_membership_deactivation_assignment"),
    )
    op.create_index("ix_membership_deactivation_assignments_notice", "membership_deactivation_assignments", ["tenant_id", "notice_id"], unique=False)

    # Tenant-side product entitlement, installation and configuration state.
    op.create_table(
        "tenant_product_entitlements",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("product_code", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'granted'"), nullable=False),
        sa.Column("source", sa.String(length=40), server_default=sa.text("'platform'"), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("granted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('granted', 'revoked')", name="ck_tenant_product_entitlements_ck_tenant_product_entitlements_status"),
        sa.CheckConstraint("length(trim(product_code)) > 0", name="ck_tenant_product_entitlements_ck_tenant_product_entitlements_product_code"),
        sa.CheckConstraint("valid_until IS NULL OR valid_from IS NULL OR valid_until > valid_from", name="ck_tenant_product_entitlements_ck_tenant_product_entitlements_validity"),
        sa.PrimaryKeyConstraint("tenant_id", "product_code", name="pk_tenant_product_entitlements"),
    )
    op.create_index("ix_tenant_product_entitlements_status", "tenant_product_entitlements", ["tenant_id", "status"], unique=False)

    op.create_table(
        "tenant_product_installations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("product_code", sa.String(length=64), nullable=False),
        sa.Column("manifest_version", sa.String(length=32), nullable=False),
        sa.Column("manifest_digest", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'installed'"), nullable=False),
        sa.Column("installed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('installing', 'installed', 'active', 'suspended', 'disabling', 'disabled')", name="ck_tenant_product_installations_ck_tenant_product_installations_status"),
        sa.CheckConstraint("length(trim(product_code)) > 0", name="ck_tenant_product_installations_ck_tenant_product_installations_product_code"),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_product_installations"),
        sa.UniqueConstraint("tenant_id", "product_code", name="uq_tenant_product_installations_product"),
    )
    op.create_index("ix_tenant_product_installations_tenant_status", "tenant_product_installations", ["tenant_id", "status"], unique=False)

    op.create_table(
        "tenant_product_configurations",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("product_code", sa.String(length=64), nullable=False),
        sa.Column("configuration", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("jsonb_typeof(configuration) = 'object'", name="ck_tenant_product_configurations_ck_tenant_product_configurations_object"),
        sa.ForeignKeyConstraint(["tenant_id", "product_code"], ["tenant_product_installations.tenant_id", "tenant_product_installations.product_code"], name="fk_tenant_product_configurations_installation", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("tenant_id", "product_code", name="pk_tenant_product_configurations"),
    )

    # Cross-product relationship service. Entity identifiers are UUID contracts,
    # deliberately without cross-product foreign keys.
    op.create_table(
        "product_relationships",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("relation_code", sa.String(length=100), nullable=False),
        sa.Column("definition_version", sa.Integer(), nullable=False),
        sa.Column("source_product", sa.String(length=64), nullable=False),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("target_product", sa.String(length=64), nullable=False),
        sa.Column("target_type", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("archived_by", sa.Uuid(), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("target_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("target_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.CheckConstraint("definition_version > 0", name="ck_product_relationships_ck_product_relationships_definition_version"),
        sa.CheckConstraint("length(trim(source_product)) > 0", name="ck_product_relationships_ck_product_relationships_source_product"),
        sa.CheckConstraint("length(trim(source_type)) > 0", name="ck_product_relationships_ck_product_relationships_source_type"),
        sa.CheckConstraint("length(trim(target_product)) > 0", name="ck_product_relationships_ck_product_relationships_target_product"),
        sa.CheckConstraint("length(trim(target_type)) > 0", name="ck_product_relationships_ck_product_relationships_target_type"),
        sa.CheckConstraint("length(trim(relation_code)) > 0", name="ck_product_relationships_ck_product_relationships_relation_code"),
        sa.CheckConstraint("jsonb_typeof(metadata) = 'object'", name="ck_product_relationships_ck_product_relationships_metadata_object"),
        sa.CheckConstraint("source_snapshot IS NULL OR jsonb_typeof(source_snapshot) = 'object'", name="ck_product_relationships_ck_product_relationships_source_snapshot_object"),
        sa.CheckConstraint("target_snapshot IS NULL OR jsonb_typeof(target_snapshot) = 'object'", name="ck_product_relationships_ck_product_relationships_target_snapshot_object"),
        sa.PrimaryKeyConstraint("id", name="pk_product_relationships"),
    )
    op.create_index("uq_product_relationships_active_pair", "product_relationships", ["tenant_id", "relation_code", "source_product", "source_type", "source_id", "target_product", "target_type", "target_id"], unique=True, postgresql_where=sa.text("deleted_at IS NULL"))
    op.create_index("ix_product_relationships_source", "product_relationships", ["tenant_id", "source_product", "source_type", "source_id", "relation_code"], unique=False, postgresql_where=sa.text("deleted_at IS NULL"))
    op.create_index("ix_product_relationships_target", "product_relationships", ["tenant_id", "target_product", "target_type", "target_id", "relation_code"], unique=False, postgresql_where=sa.text("deleted_at IS NULL"))
    op.create_index("ix_product_relationships_tenant_created", "product_relationships", ["tenant_id", "created_at"], unique=False)
    op.create_index("ix_product_relationships_deleted_at", "product_relationships", ["deleted_at"], unique=False, postgresql_where=sa.text("deleted_at IS NOT NULL"))

    op.create_table(
        "tenant_relationship_policies",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("relation_code", sa.String(length=100), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "relation_code", name="pk_tenant_relationship_policies"),
    )
    op.create_index("ix_tenant_relationship_policies_enabled", "tenant_relationship_policies", ["tenant_id", "is_enabled"], unique=False)

    op.create_table(
        "relationship_lifecycle_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("operation_id", sa.Uuid(), nullable=False),
        sa.Column("relationship_id", sa.Uuid(), nullable=True),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("relation_code", sa.String(length=100), nullable=False),
        sa.Column("definition_version", sa.Integer(), nullable=False),
        sa.Column("source_product", sa.String(length=64), nullable=False),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("target_product", sa.String(length=64), nullable=False),
        sa.Column("target_type", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("endpoint_side", sa.String(length=6), nullable=False),
        sa.Column("policy", sa.String(length=24), nullable=False),
        sa.Column("snapshot_schema_version", sa.Integer(), nullable=False),
        sa.Column("endpoint_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("reason", sa.String(length=80), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("endpoint_side IN ('source', 'target')", name="ck_relationship_lifecycle_events_ck_relationship_lifecycle_events_endpoint_side"),
        sa.CheckConstraint("policy IN ('restrict', 'preserve_tombstone', 'detach')", name="ck_relationship_lifecycle_events_ck_relationship_lifecycle_events_policy"),
        sa.CheckConstraint("snapshot_schema_version > 0", name="ck_relationship_lifecycle_events_ck_relationship_lifecycle_events_snapshot_version"),
        sa.CheckConstraint("jsonb_typeof(endpoint_snapshot) = 'object'", name="ck_relationship_lifecycle_events_ck_relationship_lifecycle_events_snapshot_object"),
        sa.PrimaryKeyConstraint("id", name="pk_relationship_lifecycle_events"),
    )
    op.create_index("ix_relationship_lifecycle_events_source", "relationship_lifecycle_events", ["tenant_id", "source_product", "source_type", "source_id"], unique=False)
    op.create_index("ix_relationship_lifecycle_events_target", "relationship_lifecycle_events", ["tenant_id", "target_product", "target_type", "target_id"], unique=False)
    op.create_index("ix_relationship_lifecycle_events_occurred_at", "relationship_lifecycle_events", ["occurred_at"], unique=False)


def downgrade() -> None:
    # Reverse dependency order. Product revisions must be downgraded first.
    op.drop_table("relationship_lifecycle_events")
    op.drop_index("ix_tenant_relationship_policies_enabled", table_name="tenant_relationship_policies")
    op.drop_table("tenant_relationship_policies")
    op.drop_index("ix_product_relationships_deleted_at", table_name="product_relationships")
    op.drop_index("ix_product_relationships_tenant_created", table_name="product_relationships")
    op.drop_index("ix_product_relationships_target", table_name="product_relationships")
    op.drop_index("ix_product_relationships_source", table_name="product_relationships")
    op.drop_index("uq_product_relationships_active_pair", table_name="product_relationships")
    op.drop_table("product_relationships")
    op.drop_table("tenant_product_configurations")
    op.drop_index("ix_tenant_product_installations_tenant_status", table_name="tenant_product_installations")
    op.drop_table("tenant_product_installations")
    op.drop_index("ix_tenant_product_entitlements_status", table_name="tenant_product_entitlements")
    op.drop_table("tenant_product_entitlements")
    op.drop_index("ix_membership_deactivation_assignments_notice", table_name="membership_deactivation_assignments")
    op.drop_table("membership_deactivation_assignments")
    op.drop_index("ix_membership_deactivation_notices_tenant_status", table_name="membership_deactivation_notices")
    op.drop_table("membership_deactivation_notices")
    op.drop_index("ix_inbox_messages_processed_at", table_name="inbox_messages")
    op.drop_table("inbox_messages")
    op.drop_index("ix_event_delivery_attempts_finished_at", table_name="event_delivery_attempts")
    op.drop_table("event_delivery_attempts")
    op.drop_index("ix_event_deliveries_lease", table_name="event_deliveries")
    op.drop_index("ix_event_deliveries_due", table_name="event_deliveries")
    op.drop_table("event_deliveries")
    op.drop_index("ix_outbox_events_tenant_occurred", table_name="outbox_events")
    op.drop_index("ix_outbox_events_pending", table_name="outbox_events")
    op.drop_table("outbox_events")
    op.drop_index("ix_audit_log_tenant_id_created_at", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_table("tenant_database_identity")
