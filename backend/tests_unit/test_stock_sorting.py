"""Сортировка склада выполняется до разбиения списка на страницы."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.modules.warehouse.stock_service import list_documents, stock_balances, stock_movements


@pytest.mark.parametrize(
    "field,expression",
    [
        ("name", "warehouse_documents.number"),
        ("status", "warehouse_documents.status"),
        ("date", "warehouse_documents.document_at"),
        ("comment", "warehouse_documents.comment"),
        ("warehouse", "SELECT warehouses.name"),
        ("lines", "SELECT count(warehouse_document_lines.id)"),
    ],
)
async def test_documents_sorting_is_scoped_and_precedes_pagination(field, expression):
    session = AsyncMock()
    session.scalars.return_value = []
    session.scalar.return_value = 0
    tenant_id = uuid4()
    await list_documents(session, tenant_id, 5, 10, sort_by=field, order="desc")
    compiled = session.scalars.await_args.args[0].compile(dialect=postgresql.dialect())
    sql = str(compiled)
    ordering = sql.split("ORDER BY", 1)[1]
    assert expression in ordering
    assert "DESC" in ordering
    assert ordering.index("DESC") < ordering.index("LIMIT")
    assert tenant_id in compiled.params.values()
    assert 5 in compiled.params.values() and 10 in compiled.params.values()


@pytest.mark.parametrize(
    "field,expression",
    [
        ("product", "warehouse_products.name"),
        ("warehouse_name", "warehouses.name"),
        ("unit", "warehouse_products.unit"),
        ("on_hand", "warehouse_stock_balances.on_hand"),
        ("reserved", "warehouse_stock_balances.reserved"),
        ("available", "warehouse_stock_balances.on_hand - warehouse_stock_balances.reserved"),
    ],
)
async def test_balance_quantities_sort_as_database_numbers(field, expression):
    session = AsyncMock()
    session.execute.return_value = []
    session.scalar.return_value = 0
    await stock_balances(session, uuid4(), None, None, 5, 10, sort_by=field, order="desc")
    sql = str(session.execute.await_args.args[0].compile(dialect=postgresql.dialect()))
    assert f"{expression} DESC" in sql.split("ORDER BY", 1)[1]


@pytest.mark.parametrize(
    "field,expression",
    [("date", "created_at"), ("quantity", "signed_quantity"), ("unit", "warehouse_products.unit")],
)
async def test_movement_sort_has_stable_identifier_tie_break(field, expression):
    session = AsyncMock()
    session.execute.return_value = []
    await stock_movements(session, uuid4(), None, None, 6, 5, sort_by=field, order="asc")
    ordering = str(session.execute.await_args.args[0].compile(dialect=postgresql.dialect())).split(
        "ORDER BY", 1
    )[1]
    assert expression in ordering and "ASC" in ordering
    assert "warehouse_stock_movements.id" in ordering
