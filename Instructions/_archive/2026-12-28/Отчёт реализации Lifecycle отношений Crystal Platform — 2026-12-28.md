# Отчёт реализации Lifecycle отношений Crystal Platform — 2026-12-28

## Итог

Выполнена первая реализационная часть этапа 4. Обработчик lifecycle подключён к физическому удалению Company, Contact, Lead, Deal и Task. Этап 4 остаётся открытым: archive/restore, публичное чтение typed lifecycle history и retention/purge требуют отдельных контрактов.

## Что реализовано

1. В `RelationshipDefinition` добавлены независимые `source_delete_policy` и `target_delete_policy`.
2. Поддержаны политики `RESTRICT`, `PRESERVE_TOMBSTONE` и `DETACH`.
3. Создана таблица `relationship_lifecycle_events` и миграция `0026_relationship_lifecycle`.
4. Snapshot schema v1 ограничена allowlist: `product_code`, `entity_type`, `entity_id`, `display_name`. Контактные данные и прочие персональные поля не копируются.
5. Для generic `PRESERVE_TOMBSTONE` сохраняется отношение, выставляется timestamp удалённой стороны и записывается snapshot. API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) показывает endpoint как `deleted` и не предоставляет route key.
6. Для generic `DETACH` активная строка soft-deleted; запись и lifecycle event сохраняют историю. `RESTRICT` блокирует удаление с HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) 409 до изменения данных.
7. Для typed FK (Foreign Key — внешний ключ, связывающий записи таблиц) и `ContactCompanyLink` provider сохраняет lifecycle event до действия FK (Foreign Key — внешний ключ, связывающий записи таблиц) `SET NULL/CASCADE`. Typed-отношения не дублируются в `product_relationships`.
8. Providers блокируют удаляемый endpoint; создание generic relationship блокирует оба endpoint в стабильном порядке. Проверка прав выполняется до получения блокировок.
9. Lifecycle-вызовы выполняются в той же транзакции, что и удаление endpoint; lifecycle service самостоятельно не делает commit.

## Проверки

- `tests/test_relationships.py`: 18 passed.
- `tests/test_migrations.py`: 4 passed.
- Полный последовательный backend Pytest: **118 passed, 1 warning in 162.79s**.
- Ruff check/format: успешно.
- mypy: успешно, 12 source files.
- Alembic head: `0026_relationship_lifecycle`.
- Все миграции и тестовая очистка выполнялись только в `crystal_crm_test`. Основная `crystal_crm` не изменялась.

Единственное предупреждение Pytest — StarletteDeprecationWarning об использовании `httpx` с `starlette.testclient`; оно не повлияло на результат.

## Оставшиеся задачи этапа 4

- Утвердить общий archive/restore контракт для сущностей. Сейчас продукты не предоставляют согласованный archive/restore API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), поэтому archive hooks не добавлялись искусственно.
- Добавить публичное чтение typed lifecycle history и решить, как оно отображается в API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/UI (User Interface — пользовательский интерфейс) отдельно от активных отношений.
- Определить retention/purge, сроки хранения и безопасное восстановление endpoint.
- Добавить тесты archive/restore, typed history API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), retention/purge, tenant isolation и транзакционного rollback для lifecycle событий.

## Изменённые файлы

### Backend

- `backend/app/modules/relationships/definitions.py`
- `backend/app/modules/relationships/lifecycle.py`
- `backend/app/modules/relationships/models.py`
- `backend/app/modules/relationships/providers.py`
- `backend/app/modules/relationships/schemas.py`
- `backend/app/modules/relationships/service.py`
- `backend/app/modules/companies/service.py`
- `backend/app/modules/contacts/service.py`
- `backend/app/modules/leads/service.py`
- `backend/app/modules/deals/service.py`
- `backend/app/modules/tasks/service.py`
- `backend/migrations/versions/0026_relationship_lifecycle.py`
- `backend/tests/test_relationships.py`
- `backend/tests/test_migrations.py`

### Документация

- `README.md`
- `documentation/architecture.html`
- `documentation/database-architecture.html`
- `Instructions/Актуальные документы и план работ Crystal Platform.md`
- `Instructions/Архитектура ядра Crystal Platform.md`
- `Instructions/План реализации межпродуктовых связей Crystal Platform.md`
- `Instructions/Спецификация универсальных межпродуктовых связей Crystal Platform.md`
- `Instructions/Отчёт реализации Lifecycle отношений Crystal Platform — 2026-12-28.md`

Коммит не создавался. Существующие незакоммиченные изменения не очищались и не перезаписывались.