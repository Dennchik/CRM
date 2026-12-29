"""Постоянные согласования физического удаления и запреты организаций.

Снимок SQL не зависит от дальнейших изменений ORM.
"""
# ruff: noqa: E501
from alembic import op

revision: str = "core_0003"
down_revision: str = "core_0002"
branch_labels = None
depends_on = None

STATEMENTS = (
    """
CREATE TABLE tenant_legal_holds (
	id UUID NOT NULL, 
	tenant_id UUID NOT NULL, 
	reference VARCHAR(160) NOT NULL, 
	reason VARCHAR(1000) NOT NULL, 
	created_by UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	released_by UUID, 
	released_at TIMESTAMP WITH TIME ZONE, 
	release_reason VARCHAR(1000), 
	CONSTRAINT pk_tenant_legal_holds PRIMARY KEY (id), 
	CONSTRAINT ck_tenant_legal_holds_release_complete CHECK ((released_at IS NULL AND released_by IS NULL AND release_reason IS NULL) OR (released_at IS NOT NULL AND released_by IS NOT NULL AND release_reason IS NOT NULL AND length(release_reason)>=8)), 
	CONSTRAINT fk_tenant_legal_holds_tenant_id_organizations FOREIGN KEY(tenant_id) REFERENCES organizations (id), 
	CONSTRAINT fk_tenant_legal_holds_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_tenant_legal_holds_released_by_users FOREIGN KEY(released_by) REFERENCES users (id)
)

""",
    """CREATE INDEX ix_tenant_legal_holds_active ON tenant_legal_holds (tenant_id, released_at)""",
    """
CREATE TABLE tenant_deletion_approvals (
	id UUID NOT NULL, 
	tenant_id UUID NOT NULL, 
	placement_id UUID NOT NULL, 
	placement_version INTEGER NOT NULL, 
	reference VARCHAR(160) NOT NULL, 
	reason VARCHAR(1000) NOT NULL, 
	target_payload JSONB NOT NULL, 
	retention_not_before TIMESTAMP WITH TIME ZONE NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	requested_by UUID NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	approved_by UUID, 
	approved_at TIMESTAMP WITH TIME ZONE, 
	approved_reason VARCHAR(1000), 
	closed_by UUID, 
	closed_at TIMESTAMP WITH TIME ZONE, 
	close_reason VARCHAR(1000), 
	operation_id UUID, 
	execution_started_at TIMESTAMP WITH TIME ZONE, 
	CONSTRAINT pk_tenant_deletion_approvals PRIMARY KEY (id), 
	CONSTRAINT ck_tenant_deletion_approvals_status CHECK (status IN ('pending','approved','rejected','revoked','executing','executed')), 
	CONSTRAINT ck_tenant_deletion_approvals_placement_version CHECK (placement_version>0), 
	CONSTRAINT ck_tenant_deletion_approvals_expires_at CHECK (expires_at>created_at), 
	CONSTRAINT ck_tenant_deletion_approvals_dual_control CHECK (approved_by IS NULL OR approved_by<>requested_by), 
	CONSTRAINT ck_tenant_deletion_approvals_target_payload CHECK (jsonb_typeof(target_payload)='object'), 
	CONSTRAINT ck_tenant_deletion_approvals_approved CHECK (status NOT IN ('approved','executing','executed') OR (approved_by IS NOT NULL AND approved_at IS NOT NULL AND approved_reason IS NOT NULL AND length(approved_reason)>=8)), 
	CONSTRAINT ck_tenant_deletion_approvals_closed CHECK (status NOT IN ('rejected','revoked') OR (closed_by IS NOT NULL AND closed_at IS NOT NULL AND close_reason IS NOT NULL AND length(close_reason)>=8)), 
	CONSTRAINT ck_tenant_deletion_approvals_execution CHECK (status NOT IN ('executing','executed') OR (operation_id IS NOT NULL AND execution_started_at IS NOT NULL)), 
	CONSTRAINT uq_tenant_deletion_approval_operation UNIQUE (operation_id), 
	CONSTRAINT fk_tenant_deletion_approvals_tenant_id_organizations FOREIGN KEY(tenant_id) REFERENCES organizations (id), 
	CONSTRAINT fk_tenant_deletion_approvals_placement_id_tenant_databa_404f FOREIGN KEY(placement_id) REFERENCES tenant_database_placements (id), 
	CONSTRAINT fk_tenant_deletion_approvals_requested_by_users FOREIGN KEY(requested_by) REFERENCES users (id), 
	CONSTRAINT fk_tenant_deletion_approvals_approved_by_users FOREIGN KEY(approved_by) REFERENCES users (id), 
	CONSTRAINT fk_tenant_deletion_approvals_closed_by_users FOREIGN KEY(closed_by) REFERENCES users (id), 
	CONSTRAINT fk_tenant_deletion_approvals_operation_id_tenant_databa_fffd FOREIGN KEY(operation_id) REFERENCES tenant_database_operations (id)
)

""",
    """CREATE INDEX ix_tenant_deletion_approvals_tenant ON tenant_deletion_approvals (tenant_id, created_at)""",
)


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)
    op.execute("""
        CREATE FUNCTION tenant_legal_hold_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP='DELETE' THEN
                RAISE EXCEPTION 'legal_hold_history_immutable' USING ERRCODE='23514';
            END IF;
            IF OLD.released_at IS NOT NULL OR NEW.released_at IS NULL OR
               (to_jsonb(NEW)-ARRAY['released_at','released_by','release_reason']) IS DISTINCT FROM
               (to_jsonb(OLD)-ARRAY['released_at','released_by','release_reason']) THEN
                RAISE EXCEPTION 'legal_hold_history_immutable' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER tenant_legal_hold_history BEFORE UPDATE OR DELETE ON tenant_legal_holds
        FOR EACH ROW EXECUTE FUNCTION tenant_legal_hold_guard()
    """)
    op.execute("""
        CREATE FUNCTION tenant_deletion_approval_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP='DELETE' THEN
                RAISE EXCEPTION 'deletion_approval_history_immutable' USING ERRCODE='23514';
            END IF;
            IF (to_jsonb(NEW)-ARRAY['status','approved_by','approved_at','approved_reason','closed_by','closed_at','close_reason','operation_id','execution_started_at']) IS DISTINCT FROM
               (to_jsonb(OLD)-ARRAY['status','approved_by','approved_at','approved_reason','closed_by','closed_at','close_reason','operation_id','execution_started_at']) OR
               OLD.status IN ('rejected','revoked','executed') OR
               (OLD.approved_by IS NOT NULL AND
                 (NEW.approved_by,NEW.approved_at,NEW.approved_reason) IS DISTINCT FROM
                 (OLD.approved_by,OLD.approved_at,OLD.approved_reason)) OR
               (OLD.operation_id IS NOT NULL AND NEW.operation_id IS DISTINCT FROM OLD.operation_id) OR
               (OLD.execution_started_at IS NOT NULL AND NEW.execution_started_at IS DISTINCT FROM OLD.execution_started_at) OR
               NOT ((OLD.status='pending' AND NEW.status IN ('approved','rejected','revoked')) OR
                    (OLD.status='approved' AND NEW.status IN ('approved','executing','revoked')) OR
                    (OLD.status='executing' AND NEW.status='executed')) THEN
                RAISE EXCEPTION 'deletion_approval_history_immutable' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER tenant_deletion_approval_history
        BEFORE UPDATE OR DELETE ON tenant_deletion_approvals
        FOR EACH ROW EXECUTE FUNCTION tenant_deletion_approval_guard()
    """)


def downgrade() -> None:
    raise RuntimeError("Удаление постоянных согласований и запретов с историей запрещено.")
