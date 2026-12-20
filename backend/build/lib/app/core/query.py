from typing import Any

from sqlalchemy import Select, asc, desc

from app.core.errors import InvalidSortFieldError
from app.core.schemas import ListQuery


def apply_list_options[*Ts](
    statement: Select[*Ts],
    model: Any,
    query: ListQuery,
    allowed_sort: set[str],
    default_sort: str,
) -> Select[*Ts]:
    """Сортировка по белому списку полей и пагинация списочного запроса."""
    field = query.sort_by or default_sort
    if field not in allowed_sort:
        raise InvalidSortFieldError()
    column = getattr(model, field)
    direction = desc if query.order == "desc" else asc
    # Второй ключ по id: при равных значениях поля порядок страниц иначе
    # недетерминирован (например, записи одной транзакции с общим created_at).
    return (
        statement.order_by(direction(column), asc(model.id)).limit(query.limit).offset(query.offset)
    )
