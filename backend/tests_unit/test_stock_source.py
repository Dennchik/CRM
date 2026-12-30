"""Составное создание черновика и межпродуктовой связи: граница транзакции."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant import TenantContext
from app.modules.relationships import service as relationships
from app.modules.warehouse import stock_service
from app.modules.warehouse.stock_schemas import DocumentFromCrmCreate


def command(entity_type="company"):
    return DocumentFromCrmCreate(
        kind="receipt",
        warehouse_id=uuid4(),
        lines=[{"product_id": uuid4(), "quantity": "1"}],
        source={"entity_type": entity_type, "entity_id": uuid4()},
    )


@pytest.mark.parametrize("entity_type", ["company", "deal"])
async def test_linked_creation_has_one_commit_and_uses_public_relationship_contract(
    monkeypatch, entity_type
):
    session = AsyncSession()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    identifier = uuid4()
    create = AsyncMock(return_value={"id": identifier})
    link = AsyncMock()
    monkeypatch.setattr(stock_service, "_create_document", create)
    monkeypatch.setattr(relationships, "create_relationship", link)
    context = TenantContext(uuid4(), uuid4(), "owner")
    data = command(entity_type)
    await stock_service.create_document_from_crm(session, context, data)
    payload = link.await_args.args[2]
    assert payload.relation_code == f"warehouse.document_{entity_type}"
    assert payload.source.entity_id == identifier
    assert payload.target.entity_id == data.source.entity_id
    assert link.await_args.kwargs == {"commit": False}
    session.commit.assert_awaited_once()
    session.rollback.assert_not_awaited()


@pytest.mark.parametrize("status", [403, 404, 409])
async def test_policy_source_access_or_archival_failure_rolls_back_document(monkeypatch, status):
    session = AsyncSession()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    monkeypatch.setattr(stock_service, "_create_document", AsyncMock(return_value={"id": uuid4()}))
    monkeypatch.setattr(
        relationships, "create_relationship", AsyncMock(side_effect=HTTPException(status))
    )
    with pytest.raises(HTTPException):
        await stock_service.create_document_from_crm(
            session, TenantContext(uuid4(), uuid4(), "owner"), command()
        )
    session.commit.assert_not_awaited()
    session.rollback.assert_awaited_once()


async def test_role_without_relationship_permission_cannot_create_unlinked_draft(monkeypatch):
    session = AsyncSession()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    create = AsyncMock()
    monkeypatch.setattr(stock_service, "_create_document", create)
    with pytest.raises(HTTPException) as error:
        await stock_service.create_document_from_crm(
            session, TenantContext(uuid4(), uuid4(), "unknown"), command()
        )
    assert error.value.status_code == 403
    create.assert_not_awaited()
    session.commit.assert_not_awaited()


def test_source_type_is_limited_to_public_crm_contracts():
    with pytest.raises(ValidationError):
        command("task")
