# Отчёт реализации typed providers Crystal Platform — 2026-12-27

**Этап:** расширение typed providers для существующих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks-связей.  
**Результат:** выполнен.

## Что реализовано

Typed providers теперь читают существующие отношения:

- Deal ↔ Company, Contact, Lead;
- Task ↔ Company, Contact, Lead;
- Company ↔ Contact через `ContactCompanyLink`;
- Lead ↔ Company, Contact;
- Task ↔ Deal через существующий `Task.deal_id`.

Lead↔Company/Contact добавлены в тот же контрактный слой, поскольку Lead уже хранит эти tenant-scoped FK (Foreign Key — внешний ключ, связывающий записи таблиц).

## Архитектурные границы

- `backend/app/modules/relationships/providers.py` реализует EntityProvider contracts и не выполняет прямые SQL-запросы (Structured Query Language — язык запросов к реляционным базам данных) к моделям чужих продуктов.
- Providers обращаются к публичным query-функциям продуктовых сервисов.
- В `deals/service.py`, `tasks/service.py`, `leads/service.py` и `contacts/service.py` добавлены tenant-scoped функции чтения собственных отношений.
- Существующие FK (Foreign Key — внешний ключ, связывающий записи таблиц) и `ContactCompanyLink` остаются источниками истины.
- Typed-связи не создают строки в `product_relationships`. Generic store остаётся только для дополнительных отношений, например `tasks.task_related_to_deal`.
- Для FK-backed (Foreign Key — внешний ключ, связывающий записи таблиц) отношений отдельная временная отметка назначения FK (Foreign Key — внешний ключ, связывающий записи таблиц) пока не хранится: API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) использует `created_at` исходной доменной записи. Для `ContactCompanyLink` используется точный timestamp link-записи. Точная история переназначения FK (Foreign Key — внешний ключ, связывающий записи таблиц) остаётся задачей отдельного audit/history/event контракта.

## Tenant policies

- Добавлена миграция `0025_typed_relationship_policies`.
- Существующим организациям добавляются enabled policies для всех текущих typed definitions; `ON CONFLICT DO NOTHING` сохраняет ранее изменённые настройки.
- Новые организации получают полный набор typed policies в транзакции регистрации.
- Generic policy `tasks.task_related_to_deal` не включается автоматически.
- Downgrade миграции защищён от удаления настроенных организацией typed policies.

Миграции 0024 и 0025 применены тестовой инфраструктурой только к `crystal_crm_test`. Основная `crystal_crm` не изменялась.

## Тестирование

- `tests/test_relationships.py`: **13 passed in 16.30s**.
- `tests/test_migrations.py`: **3 passed in 32.85s**.
- Полный последовательный backend Pytest: **112 passed, 1 warning in 118.69s**.
- Ruff check/format: успешно.
- compileall: успешно.
- mypy: успешно, 11 source files.
- `git diff --check`: успешно.
- Единственное предупреждение: StarletteDeprecationWarning об использовании `httpx` с `starlette.testclient`; тесты завершились успешно.

## Изменённые файлы

### Backend

- `backend/app/modules/relationships/providers.py`
- `backend/app/modules/relationships/definitions.py`
- `backend/app/modules/relationships/service.py`
- `backend/app/modules/deals/service.py`
- `backend/app/modules/tasks/service.py`
- `backend/app/modules/leads/service.py`
- `backend/app/modules/contacts/service.py`
- `backend/app/application/identity_access/register_organization.py`
- `backend/migrations/versions/0025_typed_relationship_policies.py`
- `backend/tests/test_relationships.py`
- `backend/tests/test_migrations.py`

### Документация

- `README.md`
- `backend/README.md`
- `documentation/architecture.html`
- `documentation/database-architecture.html`
- `Instructions/Актуальные документы и план работ Crystal Platform.md`
- `Instructions/Спецификация универсальных межпродуктовых связей Crystal Platform.md`
- `Instructions/Отчёт реализации typed providers Crystal Platform — 2026-12-27.md`

## Что остаётся

1. Lifecycle endpoints: RESTRICT, PRESERVE_TOMBSTONE, DETACH и snapshots.
2. Transactional Outbox/Inbox и worker.
3. Product Registry и динамическая регистрация доверенных product contracts.
4. Динамический UI-каталог (User Interface — пользовательский интерфейс) отношений на карточках Company, Contact и Lead.
5. Проверка расширяемости на третьем продукте.

Изменения не коммитились. Существующие пользовательские изменения и основная база данных сохранены.
