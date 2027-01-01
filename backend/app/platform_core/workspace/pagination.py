"""Ограниченная страница нескольких продуктов без чтения всех предыдущих записей."""

import base64
from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import SQLColumnExpression, and_, false, or_, true
from sqlalchemy.sql.elements import ColumnElement

from app.platform_core.workspace.contracts import DiscussionCursor, WorkspaceDiscussion


def decode_cursor(value: str | None) -> DiscussionCursor | None:
    if value is None:
        return None
    try:
        return DiscussionCursor.model_validate_json(
            base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        )
    except (ValueError, ValidationError):
        raise HTTPException(422, detail="Неверная позиция списка обсуждений.") from None


def encode_cursor(row: WorkspaceDiscussion) -> str:
    data = DiscussionCursor(
        updated_at=row.updated_at, product_code=row.product_code, kind=row.kind, id=row.id
    )
    return base64.urlsafe_b64encode(data.model_dump_json().encode()).decode().rstrip("=")


def after_cursor(
    updated: SQLColumnExpression[Any],
    kind: SQLColumnExpression[Any],
    identity: SQLColumnExpression[Any],
    product: str,
    cursor: DiscussionCursor,
) -> ColumnElement[bool]:
    tie: ColumnElement[bool] = true() if product > cursor.product_code else false()
    if product == cursor.product_code:
        tie = or_(kind > cursor.kind, and_(kind == cursor.kind, identity > cursor.id))
    return or_(updated < cursor.updated_at, and_(updated == cursor.updated_at, tie))
