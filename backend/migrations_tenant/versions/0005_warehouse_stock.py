"""Документы, неизменяемые движения, остатки и резервы WMS.

Снимок SQL не зависит от будущих изменений ORM.
"""

# Длинные строки сохраняют читаемый снимок SQL и определения PostgreSQL triggers.
# ruff: noqa: E501
from alembic import op

revision: str = "warehouse_0002"
down_revision: str = "warehouse_0001"
branch_labels = None
depends_on = None

STATEMENTS = (
    """
CREATE TABLE warehouse_command_results (
	actor_id UUID NOT NULL,
	command VARCHAR(40) NOT NULL,
	key VARCHAR(128) NOT NULL,
	fingerprint VARCHAR(64) NOT NULL,
	result JSONB,
	id UUID NOT NULL,
	tenant_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_warehouse_command_results PRIMARY KEY (id),
	CONSTRAINT uq_wms_command_actor_id_command_key UNIQUE (tenant_id, actor_id, command, key)
)
    """,
    """
CREATE TABLE warehouse_units (
	label VARCHAR(24) NOT NULL,
	quantity_scale INTEGER NOT NULL,
	id UUID NOT NULL,
	tenant_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_warehouse_units PRIMARY KEY (id),
	CONSTRAINT uq_wms_unit_id UNIQUE (tenant_id, id),
	CONSTRAINT uq_wms_unit_label UNIQUE (tenant_id, label),
	CONSTRAINT ck_warehouse_units_scale CHECK (quantity_scale BETWEEN 0 AND 6)
)
    """,
    """
CREATE TABLE warehouse_documents (
	number VARCHAR(40) NOT NULL,
	kind VARCHAR(20) NOT NULL,
	status VARCHAR(20) NOT NULL,
	warehouse_id UUID NOT NULL,
	target_warehouse_id UUID,
	reversal_of_id UUID,
	actor_id UUID NOT NULL,
	document_at TIMESTAMP WITH TIME ZONE NOT NULL,
	posted_at TIMESTAMP WITH TIME ZONE,
	posted_by UUID,
	version INTEGER NOT NULL,
	comment VARCHAR(4000) NOT NULL,
	id UUID NOT NULL,
	tenant_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_warehouse_documents PRIMARY KEY (id),
	CONSTRAINT uq_wms_doc_id UNIQUE (tenant_id, id),
	CONSTRAINT uq_wms_doc_number UNIQUE (tenant_id, number),
	CONSTRAINT uq_wms_doc_reversal_of_id UNIQUE (tenant_id, reversal_of_id),
	CONSTRAINT fk_stock_doc_warehouse FOREIGN KEY(tenant_id, warehouse_id) REFERENCES warehouses (tenant_id, id),
	CONSTRAINT fk_stock_doc_target FOREIGN KEY(tenant_id, target_warehouse_id) REFERENCES warehouses (tenant_id, id),
	CONSTRAINT fk_stock_doc_original FOREIGN KEY(tenant_id, reversal_of_id) REFERENCES warehouse_documents (tenant_id, id),
	CONSTRAINT ck_warehouse_documents_kind CHECK (kind IN ('receipt','issue','transfer','adjustment','reversal')),
	CONSTRAINT ck_warehouse_documents_status CHECK (status IN ('draft','posted','cancelled','reversed')),
	CONSTRAINT ck_warehouse_documents_version CHECK (version > 0),
	CONSTRAINT ck_warehouse_documents_target CHECK ((kind = 'transfer') = (target_warehouse_id IS NOT NULL)),
	CONSTRAINT ck_warehouse_documents_different CHECK (target_warehouse_id IS NULL OR target_warehouse_id <> warehouse_id),
	CONSTRAINT ck_warehouse_documents_reversal CHECK ((kind = 'reversal') = (reversal_of_id IS NOT NULL))
)
    """,
    """
CREATE INDEX ix_stock_documents_tenant_created ON warehouse_documents (tenant_id, created_at)
    """,
    """
CREATE TABLE warehouse_document_history (
	document_id UUID NOT NULL,
	actor_id UUID NOT NULL,
	action VARCHAR(32) NOT NULL,
	details JSONB NOT NULL,
	id UUID NOT NULL,
	tenant_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_warehouse_document_history PRIMARY KEY (id),
	CONSTRAINT fk_stock_history_doc FOREIGN KEY(tenant_id, document_id) REFERENCES warehouse_documents (tenant_id, id)
)
    """,
    """
CREATE TABLE warehouse_document_lines (
	document_id UUID NOT NULL,
	product_id UUID NOT NULL,
	line_no INTEGER NOT NULL,
	quantity NUMERIC(24, 6) NOT NULL,
	counted_from NUMERIC(24, 6),
	stock_version INTEGER,
	snapshot JSONB NOT NULL,
	id UUID NOT NULL,
	tenant_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_warehouse_document_lines PRIMARY KEY (id),
	CONSTRAINT uq_wms_line_id UNIQUE (tenant_id, id),
	CONSTRAINT uq_wms_line_document_id_line_no UNIQUE (tenant_id, document_id, line_no),
	CONSTRAINT uq_wms_line_document_id_product_id UNIQUE (tenant_id, document_id, product_id),
	CONSTRAINT fk_stock_line_doc FOREIGN KEY(tenant_id, document_id) REFERENCES warehouse_documents (tenant_id, id),
	CONSTRAINT fk_stock_line_product FOREIGN KEY(tenant_id, product_id) REFERENCES warehouse_products (tenant_id, id),
	CONSTRAINT ck_warehouse_document_lines_quantity CHECK (quantity >= 0)
)
    """,
    """
CREATE TABLE warehouse_reservations (
	warehouse_id UUID NOT NULL,
	product_id UUID NOT NULL,
	initial NUMERIC(24, 6) NOT NULL,
	consumed NUMERIC(24, 6) NOT NULL,
	released NUMERIC(24, 6) NOT NULL,
	remaining NUMERIC(24, 6) NOT NULL,
	actor_id UUID NOT NULL,
	comment VARCHAR(4000) NOT NULL,
	id UUID NOT NULL,
	tenant_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_warehouse_reservations PRIMARY KEY (id),
	CONSTRAINT uq_wms_reserve_id UNIQUE (tenant_id, id),
	CONSTRAINT fk_stock_reserve_warehouse FOREIGN KEY(tenant_id, warehouse_id) REFERENCES warehouses (tenant_id, id),
	CONSTRAINT fk_stock_reserve_product FOREIGN KEY(tenant_id, product_id) REFERENCES warehouse_products (tenant_id, id),
	CONSTRAINT ck_warehouse_reservations_parts CHECK (initial > 0 AND consumed >= 0 AND released >= 0 AND remaining >= 0),
	CONSTRAINT ck_warehouse_reservations_total CHECK (initial = consumed + released + remaining)
)
    """,
    """
CREATE INDEX ix_stock_reserve_pair ON warehouse_reservations (tenant_id, warehouse_id, product_id, remaining)
    """,
    """
CREATE TABLE warehouse_stock_balances (
	warehouse_id UUID NOT NULL,
	product_id UUID NOT NULL,
	on_hand NUMERIC(24, 6) NOT NULL,
	reserved NUMERIC(24, 6) NOT NULL,
	stock_version INTEGER NOT NULL,
	id UUID NOT NULL,
	tenant_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_warehouse_stock_balances PRIMARY KEY (id),
	CONSTRAINT uq_wms_balance_warehouse_id_product_id UNIQUE (tenant_id, warehouse_id, product_id),
	CONSTRAINT fk_stock_balance_warehouse FOREIGN KEY(tenant_id, warehouse_id) REFERENCES warehouses (tenant_id, id),
	CONSTRAINT fk_stock_balance_product FOREIGN KEY(tenant_id, product_id) REFERENCES warehouse_products (tenant_id, id),
	CONSTRAINT ck_warehouse_stock_balances_available CHECK (on_hand >= reserved AND reserved >= 0)
)
    """,
    """
CREATE TABLE warehouse_reservation_entries (
	reservation_id UUID NOT NULL,
	document_line_id UUID,
	kind VARCHAR(16) NOT NULL,
	quantity NUMERIC(24, 6) NOT NULL,
	actor_id UUID NOT NULL,
	id UUID NOT NULL,
	tenant_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_warehouse_reservation_entries PRIMARY KEY (id),
	CONSTRAINT fk_stock_entry_reserve FOREIGN KEY(tenant_id, reservation_id) REFERENCES warehouse_reservations (tenant_id, id),
	CONSTRAINT fk_stock_entry_line FOREIGN KEY(tenant_id, document_line_id) REFERENCES warehouse_document_lines (tenant_id, id),
	CONSTRAINT uq_wms_entry_reservation_id_document_line_id UNIQUE (tenant_id, reservation_id, document_line_id),
	CONSTRAINT ck_warehouse_reservation_entries_entry CHECK (kind IN ('created','consumed','released') AND quantity > 0)
)
    """,
    """
CREATE TABLE warehouse_stock_movements (
	document_line_id UUID NOT NULL,
	warehouse_id UUID NOT NULL,
	product_id UUID NOT NULL,
	signed_quantity NUMERIC(24, 6) NOT NULL,
	leg INTEGER NOT NULL,
	reverses_movement_id UUID,
	id UUID NOT NULL,
	tenant_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_warehouse_stock_movements PRIMARY KEY (id),
	CONSTRAINT uq_wms_move_id UNIQUE (tenant_id, id),
	CONSTRAINT uq_wms_move_document_line_id_leg UNIQUE (tenant_id, document_line_id, leg),
	CONSTRAINT uq_wms_move_reverses_movement_id UNIQUE (tenant_id, reverses_movement_id),
	CONSTRAINT fk_stock_move_line FOREIGN KEY(tenant_id, document_line_id) REFERENCES warehouse_document_lines (tenant_id, id),
	CONSTRAINT fk_stock_move_warehouse FOREIGN KEY(tenant_id, warehouse_id) REFERENCES warehouses (tenant_id, id),
	CONSTRAINT fk_stock_move_product FOREIGN KEY(tenant_id, product_id) REFERENCES warehouse_products (tenant_id, id),
	CONSTRAINT fk_stock_move_original FOREIGN KEY(tenant_id, reverses_movement_id) REFERENCES warehouse_stock_movements (tenant_id, id),
	CONSTRAINT ck_warehouse_stock_movements_nonzero CHECK (signed_quantity <> 0)
)
    """,
    """
CREATE INDEX ix_stock_move_pair ON warehouse_stock_movements (tenant_id, warehouse_id, product_id, created_at)
    """,
)


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)
    op.execute("ALTER TABLE warehouse_products ADD COLUMN unit_id UUID")
    op.execute("""
        INSERT INTO warehouse_units(id, tenant_id, label, quantity_scale)
        SELECT md5(tenant_id::text || ':' || unit)::uuid, tenant_id, unit,
               CASE WHEN unit = 'шт.' THEN 0 ELSE 6 END
        FROM warehouse_products GROUP BY tenant_id, unit
    """)
    op.execute("""
        UPDATE warehouse_products SET unit_id = md5(tenant_id::text || ':' || unit)::uuid
    """)
    op.execute("ALTER TABLE warehouse_products ALTER COLUMN unit_id SET NOT NULL")
    op.execute("""
        ALTER TABLE warehouse_products ADD CONSTRAINT fk_warehouse_product_unit
        FOREIGN KEY (tenant_id, unit_id) REFERENCES warehouse_units(tenant_id, id)
    """)
    _guards()


def _guards() -> None:
    op.execute("""
        CREATE FUNCTION warehouse_reject_history_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'warehouse_history_immutable' USING ERRCODE = '23514'; END $$
    """)
    for table in (
        "warehouse_stock_movements",
        "warehouse_reservation_entries",
        "warehouse_document_history",
    ):
        op.execute(
            f"CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION warehouse_reject_history_change()"
        )
    op.execute("""
        CREATE FUNCTION warehouse_guard_document() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'warehouse_document_immutable' USING ERRCODE = '23514';
            END IF;
            IF OLD.status <> 'draft' AND NOT (
                OLD.status = 'posted' AND NEW.status = 'reversed' AND NEW.version = OLD.version + 1
                AND (to_jsonb(NEW) - ARRAY['status','version','updated_at']) =
                    (to_jsonb(OLD) - ARRAY['status','version','updated_at'])
            ) THEN RAISE EXCEPTION 'warehouse_document_immutable' USING ERRCODE = '23514'; END IF;
            RETURN NEW;
        END $$
    """)
    op.execute(
        "CREATE TRIGGER guard_document BEFORE UPDATE OR DELETE ON warehouse_documents FOR EACH ROW EXECUTE FUNCTION warehouse_guard_document()"
    )
    op.execute("""
        CREATE FUNCTION warehouse_guard_line() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE item record; state text;
        BEGIN
            IF TG_OP = 'DELETE' THEN item := OLD; ELSE item := NEW; END IF;
            SELECT status INTO state FROM warehouse_documents WHERE tenant_id=item.tenant_id AND id=item.document_id FOR UPDATE;
            IF state IS DISTINCT FROM 'draft' THEN
                RAISE EXCEPTION 'warehouse_line_immutable' USING ERRCODE = '23514';
            END IF;
            IF TG_OP = 'UPDATE' AND (OLD.tenant_id,OLD.document_id) IS DISTINCT FROM (NEW.tenant_id,NEW.document_id) THEN
                RAISE EXCEPTION 'warehouse_line_reparent_forbidden' USING ERRCODE = '23514';
            END IF;
            RETURN item;
        END $$
    """)
    op.execute(
        "CREATE TRIGGER guard_line BEFORE INSERT OR UPDATE OR DELETE ON warehouse_document_lines FOR EACH ROW EXECUTE FUNCTION warehouse_guard_line()"
    )
    op.execute("""
        CREATE FUNCTION warehouse_guard_movement() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE state text; expected_product uuid;
        BEGIN
            SELECT doc.status, line.product_id INTO state, expected_product
            FROM warehouse_document_lines line JOIN warehouse_documents doc
                ON (doc.tenant_id,doc.id)=(line.tenant_id,line.document_id)
            WHERE line.tenant_id=NEW.tenant_id AND line.id=NEW.document_line_id FOR UPDATE OF doc;
            IF state IS DISTINCT FROM 'draft' OR expected_product IS DISTINCT FROM NEW.product_id THEN
                RAISE EXCEPTION 'warehouse_invalid_movement' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute(
        "CREATE TRIGGER guard_movement BEFORE INSERT ON warehouse_stock_movements FOR EACH ROW EXECUTE FUNCTION warehouse_guard_movement()"
    )
    op.execute("""
        CREATE FUNCTION warehouse_guard_command() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' OR OLD.result IS NOT NULL THEN
                RAISE EXCEPTION 'warehouse_command_immutable' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute(
        "CREATE TRIGGER guard_command BEFORE UPDATE OR DELETE ON warehouse_command_results FOR EACH ROW EXECUTE FUNCTION warehouse_guard_command()"
    )
    op.execute("""
        CREATE FUNCTION warehouse_guard_unit() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF EXISTS (SELECT 1 FROM warehouse_products p WHERE p.tenant_id=OLD.tenant_id AND p.unit_id=OLD.id
                AND (EXISTS (SELECT 1 FROM warehouse_stock_movements m WHERE m.tenant_id=p.tenant_id AND m.product_id=p.id)
                OR EXISTS (SELECT 1 FROM warehouse_reservations r WHERE r.tenant_id=p.tenant_id AND r.product_id=p.id))) THEN
                RAISE EXCEPTION 'warehouse_unit_locked' USING ERRCODE = '23514';
            END IF;
            IF TG_OP='DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END $$
    """)
    op.execute(
        "CREATE TRIGGER guard_unit BEFORE UPDATE OR DELETE ON warehouse_units FOR EACH ROW EXECUTE FUNCTION warehouse_guard_unit()"
    )


def downgrade() -> None:
    raise RuntimeError(
        "Откат складской истории запрещён; используйте восстановление резервной копии."
    )
