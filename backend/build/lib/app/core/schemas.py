from typing import Literal

from pydantic import BaseModel, Field


class ListQuery(BaseModel):
    """Общие параметры списочных запросов: пагинация и сортировка."""

    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)
    sort_by: str | None = None
    order: Literal["asc", "desc"] = "desc"


class ListResponse[ItemT](BaseModel):
    """Единый контракт списочного ответа."""

    items: list[ItemT]
    total: int
    limit: int
    offset: int
