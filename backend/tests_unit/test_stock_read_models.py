"""Контракты чтения склада: точные количества и ограничения организации в запросах."""

from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.modules.warehouse.stock_models import StockBalance, StockDocument, StockLine, StockMovement
from app.modules.warehouse.stock_schemas import BalancePage, DocumentPage, MovementResponse
from app.modules.warehouse.stock_service import list_documents, stock_balances, stock_movements


async def test_balances_search_and_total_share_tenant_filters_and_preserve_decimals():
    tenant_id, warehouse_id, product_id = uuid4(), uuid4(), uuid4()
    balance = StockBalance(
        tenant_id=tenant_id,
        warehouse_id=warehouse_id,
        product_id=product_id,
        on_hand=Decimal("9007199254740993.123456"),
        reserved=Decimal("0.000001"),
        stock_version=4,
    )
    session = AsyncMock()
    session.execute.return_value = [(balance, "Основной", "Кабель", "К-01", "м")]
    session.scalar.return_value = 61

    result = await stock_balances(
        session, tenant_id, warehouse_id, product_id, 50, 50, search="  50%_  "
    )
    page = BalancePage.model_validate(result)
    assert page.total == 61 and page.offset == 50
    assert page.items[0].available == "9007199254740993.123455"
    assert page.items[0].warehouse_name == "Основной"
    assert page.items[0].product_sku == "К-01"
    assert page.items[0].unit == "м"

    for call in (session.execute.await_args, session.scalar.await_args):
        compiled = call.args[0].compile(dialect=postgresql.dialect())
        sql = str(compiled)
        assert "stock_balances.tenant_id =" in sql
        assert "warehouses.tenant_id = warehouse_stock_balances.tenant_id" in sql
        assert "warehouse_products.tenant_id = warehouse_stock_balances.tenant_id" in sql
        assert tenant_id in compiled.params.values()
        assert warehouse_id in compiled.params.values()
        assert product_id in compiled.params.values()
        assert "50/%/_" in compiled.params.values()
        assert "ESCAPE '/'" in sql


async def test_movements_preserve_storno_identity_and_filter_selected_stock_pair():
    tenant_id, warehouse_id, product_id, reversed_id = (uuid4() for _ in range(4))
    movement = StockMovement(
        id=uuid4(),
        tenant_id=tenant_id,
        document_line_id=uuid4(),
        warehouse_id=warehouse_id,
        product_id=product_id,
        signed_quantity=Decimal("-0.000001"),
        created_at=datetime.now(UTC),
        reverses_movement_id=reversed_id,
    )
    session = AsyncMock()
    session.execute.return_value = [(movement, "Архивный склад", "Кабель", "К-01", "м")]

    result = await stock_movements(session, tenant_id, warehouse_id, product_id, 51, 100)
    response = MovementResponse.model_validate(result[0])
    assert response.quantity == "-0.000001"
    assert response.reverses_movement_id == reversed_id
    assert response.warehouse_name == "Архивный склад"
    statement = session.execute.await_args.args[0]
    compiled = statement.compile(dialect=postgresql.dialect())
    assert "stock_movements.tenant_id =" in str(compiled)
    assert "warehouses.tenant_id = warehouse_stock_movements.tenant_id" in str(compiled)
    assert "warehouse_products.tenant_id = warehouse_stock_movements.tenant_id" in str(compiled)
    assert all(
        value in compiled.params.values()
        for value in (
            tenant_id,
            warehouse_id,
            product_id,
            51,
            100,
        )
    )


async def test_empty_stock_page_keeps_pagination_contract():
    session = AsyncMock()
    session.execute.return_value = []
    session.scalar.return_value = 0
    result = await stock_balances(session, uuid4(), None, None, 50, 0)
    assert BalancePage.model_validate(result).items == []
    assert result["total"] == 0


async def test_documents_batch_loads_lines_and_names_with_tenant_filters():
    tenant_id, source_id, target_id = (uuid4() for _ in range(3))
    documents = [
        StockDocument(
            id=uuid4(),
            tenant_id=tenant_id,
            number=str(index),
            kind="transfer",
            status="draft",
            version=2,
            warehouse_id=source_id,
            target_warehouse_id=target_id,
            document_at=datetime.now(UTC),
            created_at=datetime.now(UTC),
            actor_id=uuid4(),
            posted_at=None,
            comment="Проверка 50%_",
        )
        for index in range(2)
    ]
    lines = [
        StockLine(
            id=uuid4(),
            tenant_id=tenant_id,
            document_id=item.id,
            line_no=1,
            product_id=uuid4(),
            quantity=Decimal("12.500000"),
            snapshot={"name": "Товар", "sku": "Т-01", "unit": "м"},
        )
        for item in documents
    ]
    session = AsyncMock()
    session.scalars.side_effect = [documents, lines]
    result_rows = Mock()
    result_rows.tuples.return_value.all.return_value = [
        (source_id, "Отправитель"),
        (target_id, "Получатель"),
    ]
    session.execute.return_value = result_rows
    session.scalar.return_value = 57

    result = await list_documents(
        session,
        tenant_id,
        50,
        50,
        search=" 50%_ ",
        kind="transfer",
        status="draft",
    )
    page = DocumentPage.model_validate(result)
    assert page.total == 57 and page.offset == 50
    assert page.items[0].warehouse_name == "Отправитель"
    assert page.items[0].target_warehouse_name == "Получатель"
    assert page.items[0].lines[0].quantity == "12.500000"
    assert page.items[0].lines[0].id != page.items[1].lines[0].id
    assert session.scalars.await_count == 2
    assert session.execute.await_count == 1
    assert session.scalar.await_count == 1

    for call in [
        *session.scalars.await_args_list,
        session.execute.await_args,
        session.scalar.await_args,
    ]:
        compiled = call.args[0].compile(dialect=postgresql.dialect())
        assert tenant_id in compiled.params.values()
        assert "tenant_id =" in str(compiled)
    for call in (session.scalars.await_args_list[0], session.scalar.await_args):
        compiled = call.args[0].compile(dialect=postgresql.dialect())
        assert all(value in compiled.params.values() for value in ("50/%/_", "transfer", "draft"))
        assert "ESCAPE '/'" in str(compiled)


async def test_empty_document_page_does_not_read_unrelated_lines_or_warehouses():
    session = AsyncMock()
    session.scalars.return_value = []
    session.scalar.return_value = 0
    result = await list_documents(session, uuid4(), 50, 0)
    assert DocumentPage.model_validate(result).items == []
    assert result["total"] == 0
    assert session.scalars.await_count == 1
    session.execute.assert_not_awaited()
