"""Core Outbox/Inbox и история короткой передачи поручений TDM."""

# Снимок SQL не зависит от дальнейшего изменения ORM.
# ruff: noqa: E501
from alembic import op

revision: str = "core_0002"
down_revision: str = "core_0001"
branch_labels = None
depends_on = None

STATEMENTS = (
    """
CREATE TABLE core_outbox_events (
	id UUID NOT NULL,
	tenant_id UUID,
	event_type VARCHAR(160) NOT NULL,
	schema_version INTEGER NOT NULL,
	producer VARCHAR(64) NOT NULL,
	event_key VARCHAR(200),
	payload JSONB NOT NULL,
	occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
	correlation_id UUID,
	causation_id UUID,
	status VARCHAR(20) DEFAULT 'pending' NOT NULL,
	attempts INTEGER DEFAULT '0' NOT NULL,
	replay_count INTEGER DEFAULT '0' NOT NULL,
	available_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	dispatched_at TIMESTAMP WITH TIME ZONE,
	last_error_type VARCHAR(200),
	CONSTRAINT pk_core_outbox_events PRIMARY KEY (id),
	CONSTRAINT uq_core_event_key UNIQUE (event_key),
	CONSTRAINT ck_core_outbox_events_counters CHECK (schema_version > 0 AND attempts >= 0 AND replay_count >= 0),
	CONSTRAINT ck_core_outbox_events_status CHECK (status IN ('pending','retry','dispatched','dead')),
	CONSTRAINT ck_core_outbox_events_payload CHECK (jsonb_typeof(payload) = 'object')
)
    """,
    """
CREATE INDEX ix_core_outbox_due ON core_outbox_events (event_type, status, available_at, created_at, id)
    """,
    """
CREATE INDEX ix_core_outbox_tenant ON core_outbox_events (tenant_id, created_at)
    """,
    """
CREATE TABLE core_inbox_messages (
	id UUID NOT NULL,
	event_id UUID NOT NULL,
	consumer_code VARCHAR(100) NOT NULL,
	processed_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_core_inbox_messages PRIMARY KEY (id),
	CONSTRAINT uq_core_inbox_consumer_event UNIQUE (consumer_code, event_id),
	CONSTRAINT fk_core_inbox_messages_event_id_core_outbox_events FOREIGN KEY(event_id) REFERENCES core_outbox_events (id) ON DELETE RESTRICT
)
    """,
    """
CREATE TABLE core_event_attempts (
	id UUID NOT NULL,
	event_id UUID NOT NULL,
	attempt_no INTEGER NOT NULL,
	replay_count INTEGER NOT NULL,
	outcome VARCHAR(20) NOT NULL,
	error_type VARCHAR(200),
	finished_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_core_event_attempts PRIMARY KEY (id),
	CONSTRAINT uq_core_event_attempt UNIQUE (event_id, replay_count, attempt_no),
	CONSTRAINT ck_core_event_attempts_counters CHECK (attempt_no > 0 AND replay_count >= 0),
	CONSTRAINT ck_core_event_attempts_outcome CHECK (outcome IN ('dispatched','retry','dead')),
	CONSTRAINT fk_core_event_attempts_event_id_core_outbox_events FOREIGN KEY(event_id) REFERENCES core_outbox_events (id) ON DELETE RESTRICT
)
    """,
)


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)
    op.execute("""
        CREATE FUNCTION core_event_immutable_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'core_event_history_immutable' USING ERRCODE='23514'; END $$
    """)
    op.execute("""
        CREATE FUNCTION core_event_guard_fact() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP='DELETE' THEN
                RAISE EXCEPTION 'core_event_fact_immutable' USING ERRCODE='23514';
            END IF;
            IF (to_jsonb(NEW) - ARRAY['status','attempts','replay_count','available_at','dispatched_at','last_error_type'])
                IS DISTINCT FROM
               (to_jsonb(OLD) - ARRAY['status','attempts','replay_count','available_at','dispatched_at','last_error_type'])
            THEN RAISE EXCEPTION 'core_event_fact_immutable' USING ERRCODE='23514'; END IF;
            RETURN NEW;
        END $$
    """)
    op.execute(
        "CREATE TRIGGER core_event_fact_guard BEFORE UPDATE OR DELETE ON core_outbox_events FOR EACH ROW EXECUTE FUNCTION core_event_guard_fact()"
    )
    for table in ("core_inbox_messages", "core_event_attempts"):
        op.execute(
            f"CREATE TRIGGER core_event_history_guard BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION core_event_immutable_history()"
        )


def downgrade() -> None:
    raise RuntimeError(
        "Удаление Core Outbox с историей запрещено. Используйте согласованное восстановление."
    )
