# Отчёт — TDM (Tenant Database Manager — менеджер баз данных организаций)-1: разделение ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) metadata и migration domains

**Дата:** 28.12.2026  
**Результат:** подготовлены независимые Core/Tenant ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) metadata и Alembic entry points. Runtime приложения и существующая БД не переключались.

## Реализовано

- Созданы `CoreBase` и `TenantBase` с независимыми `MetaData`.
- `Organization`, `User`, `AuthSession`, `Membership` перенесены на Core metadata.
- Все текущие CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks/WMS (Warehouse Management System — система управления складом), Tenant Product Registry, Relationship, tenant AuditLog/Outbox/Inbox и Membership deactivation models переведены на Tenant metadata.
- Межбазовые FK (Foreign Key — внешний ключ, связывающий записи таблиц) из Tenant models на `organizations`, `users` и `memberships` удалены из новой ORM-модели (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных); соответствующие значения остаются UUID (Universally Unique Identifier — универсальный уникальный идентификатор). Tenant-local FK (Foreign Key — внешний ключ, связывающий записи таблиц) между бизнес-таблицами и event/lifecycle таблицами сохранены.
- Создана единая точка импорта моделей `backend/app/db/metadata.py`.
- Подготовлены независимые Core/Tenant Alembic configs и env; новые контуры используют только `CRYSTAL_CORE_DATABASE_URL` / `CRYSTAL_TENANT_DATABASE_URL` без fallback на legacy URL (Uniform Resource Locator — адрес ресурса в сети).
- Legacy Alembic chain сохранена и переведена в immutable режим без autogenerate, чтобы не предложить удаление legacy FK (Foreign Key — внешний ключ, связывающий записи таблиц).
- Обновлены единый план, архитектурный документ и TDM (Tenant Database Manager — менеджер баз данных организаций) specification.

## Изменённые файлы

- `backend/app/db/base.py`
- `backend/app/db/mixins.py`
- `backend/app/db/metadata.py`
- `backend/app/platform_core/identity/models.py`
- `backend/app/modules/activities/models.py`
- `backend/app/modules/audit/models.py`
- `backend/app/modules/companies/models.py`
- `backend/app/modules/contacts/models.py`
- `backend/app/modules/deals/models.py`
- `backend/app/modules/events/models.py`
- `backend/app/modules/identity_access/models.py`
- `backend/app/modules/leads/models.py`
- `backend/app/modules/product_registry/models.py`
- `backend/app/modules/relationships/models.py`
- `backend/app/modules/tasks/models.py`
- `backend/app/modules/warehouse/models.py`
- `backend/migrations/env.py`
- `backend/alembic-core.ini`, `backend/alembic-tenant.ini`
- `backend/migrations_core/env.py`, `backend/migrations_core/script.py.mako`, `backend/migrations_core/README.md`, `backend/migrations_core/versions/README.md`
- `backend/migrations_tenant/env.py`, `backend/migrations_tenant/script.py.mako`, `backend/migrations_tenant/README.md`, `backend/migrations_tenant/versions/README.md`
- `Instructions/№ 01 — План работ Crystal Platform — 2026-12-28.md`
- `Instructions/Архитектура ядра Crystal Platform.md`
- `Instructions/Проект Tenant Database Manager Crystal Platform.md`

## Границы и проверки

- Текущий runtime всё ещё использует один `CRYSTAL_DATABASE_URL`, один Engine и одну AsyncSession.
- Новые migration chains пока не содержат baseline revisions. Они намеренно не генерировались до финализации схемы и проверки на отдельных целевых БД.
- Core Audit/Outbox, Database Registry, SecretProvider, bounded Engine pool, provisioning и tenant routing не реализованы этим этапом.
- Существующие физические FK (Foreign Key — внешний ключ, связывающий записи таблиц) в legacy DB (Database — база данных) не удалялись; миграции не запускались, данные не перемещались.
- Не запускались Python, pytest, Ruff, mypy, compileall, npm (Node Package Manager — менеджер пакетов Node.js), Vite, сборки и любые другие процессы. Изменения проверены только повторным чтением файлов и сверкой зависимостей по Graphify baseline.

## Следующий этап по плану

TDM (Tenant Database Manager — менеджер баз данных организаций)-2 — Platform Core Database Registry, SecretProvider contract и ограниченный Tenant Engine pool manager. Переключение production traffic и миграция данных не входят в этот этап.
