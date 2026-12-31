# Отчёт: TDM (Tenant Database Manager — менеджер баз данных организаций)-3 — разделение API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и транзакций Core/Tenant
Дата: 2026-12-28

## Статус

**TDM (Tenant Database Manager — менеджер баз данных организаций)-3: [~] — основная API-граница (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) реализована в коде, но отдельный runtime пока нельзя включать.** Core/Tenant baseline migrations, production SecretProvider, Event Worker routing и межбазовые workflows регистрации/деактивации остаются следующими обязательными этапами.

## Что сделано

1. Добавлен отдельный Core Engine/session factory в `app/core/database.py`. Core и Tenant получают разные `AsyncSession`; Core connection освобождается до открытия Tenant session.
2. Создан TDM (Tenant Database Manager — менеджер баз данных организаций) runtime composition root `app/platform_core/database_registry/runtime.py`. FastAPI lifespan создаёт resolver при наличии `CRYSTAL_CORE_DATABASE_URL`; Tenant session dependency разрешает размещение только через Registry.
3. В `app/api/v1/deps.py` добавлены Core user/Membership verification, Core permission/product guards, Tenant session dependency и fail-closed legacy dependency.
4. На Core verification + Tenant session переведены CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами), Tasks, Task Templates, Warehouse, Relationships, Tenant Product Registry и Audit endpoints.
5. Auth endpoints используют Core session; legacy Tenant Audit recorder сохраняется для legacy DB (Database — база данных), а отдельный Core URL (Uniform Resource Locator — адрес ресурса в сети) использует новый Platform Identity Audit recorder.
6. Organization read endpoints переведены на Core session. Registration и Membership deactivation блокируются HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) 503 при включённом Core URL (Uniform Resource Locator — адрес ресурса в сети), так как их cross-DB (Database — база данных) workflow ещё не реализован.
7. Вынесены Core Identity Directory contracts: пакетное tenant-scoped получение имён и проверка активных участников. Deals, Tasks и Activities больше не выполняют JOIN к Core User через Tenant DB (Database — база данных).
8. Добавлена Core ORM-модель (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) `PlatformAuditLog`, её recorder и регистрация в Core metadata.
9. Health readiness в Core-режиме проверяет наличие обязательных Core таблиц. Event Worker блокирует запуск приложения при активном Core routing, пока не будет переведён на TDM (Tenant Database Manager — менеджер баз данных организаций).
10. Тестовый fixture принудительно очищает `CRYSTAL_CORE_DATABASE_URL`, остаётся на `crystal_crm_test` и закрывает Core/legacy Engine pools.

## Изменённые файлы

### Runtime, API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и конфигурация
- [backend/app/core/database.py](../../../backend/app/core/database.py)
- [backend/app/core/config.py](../../../backend/app/core/config.py)
- [backend/app/core/tenant.py](../../../backend/app/core/tenant.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/deps.py](../../../backend/app/api/v1/deps.py)
- [backend/app/main.py](../../../backend/app/main.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/auth.py](../../../backend/app/api/v1/endpoints/auth.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/organizations.py](../../../backend/app/api/v1/endpoints/organizations.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/health.py](../../../backend/app/api/v1/endpoints/health.py)

### Tenant API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), переведённые на новые зависимости
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/activities.py](../../../backend/app/api/v1/endpoints/activities.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/audit.py](../../../backend/app/api/v1/endpoints/audit.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/companies.py](../../../backend/app/api/v1/endpoints/companies.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/contacts.py](../../../backend/app/api/v1/endpoints/contacts.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/deals.py](../../../backend/app/api/v1/endpoints/deals.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/leads.py](../../../backend/app/api/v1/endpoints/leads.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/pipelines.py](../../../backend/app/api/v1/endpoints/pipelines.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/product_registry.py](../../../backend/app/api/v1/endpoints/product_registry.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/relationships.py](../../../backend/app/api/v1/endpoints/relationships.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/tasks.py](../../../backend/app/api/v1/endpoints/tasks.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/task_templates.py](../../../backend/app/api/v1/endpoints/task_templates.py)
- [backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/warehouse.py](../../../backend/app/api/v1/endpoints/warehouse.py)

### Core Identity, Audit и tenant services
- [backend/app/platform_core/database_registry/runtime.py](../../../backend/app/platform_core/database_registry/runtime.py) — новый файл
- [backend/app/platform_core/audit/__init__.py](../../../backend/app/platform_core/audit/__init__.py) — новый файл
- [backend/app/platform_core/audit/models.py](../../../backend/app/platform_core/audit/models.py) — новый файл
- [backend/app/platform_core/audit/service.py](../../../backend/app/platform_core/audit/service.py) — новый файл
- [backend/app/platform_core/identity/directory.py](../../../backend/app/platform_core/identity/directory.py) — новый файл
- [backend/app/platform_core/identity/service.py](../../../backend/app/platform_core/identity/service.py)
- [backend/app/modules/identity_access/service.py](../../../backend/app/modules/identity_access/service.py)
- [backend/app/modules/identity_access/schemas.py](../../../backend/app/modules/identity_access/schemas.py)
- [backend/app/modules/activities/service.py](../../../backend/app/modules/activities/service.py)
- [backend/app/modules/deals/service.py](../../../backend/app/modules/deals/service.py)
- [backend/app/modules/tasks/service.py](../../../backend/app/modules/tasks/service.py)

### Metadata, тестовая изоляция и документация
- [backend/app/db (Database — база данных)/metadata.py](../../../backend/app/db/metadata.py)
- [backend/app/db (Database — база данных)/mixins.py](../../../backend/app/db/mixins.py)
- [backend/app/core/schemas.py](../../../backend/app/core/schemas.py)
- [backend/tests/conftest.py](../../../backend/tests/conftest.py)
- [Instructions/№ 01 — План работ Crystal Platform — 2026-12-28.md](../../№%2001%20—%20План%20работ%20Crystal%20Platform%20—%202026-12-28.md)
- [Instructions/Проект Tenant Database Manager Crystal Platform.md](../../Проект%20Tenant%20Database%20Manager%20Crystal%20Platform.md)

## Обязательные ограничения перед включением Core/Tenant routing

- Создать и применить Core/Tenant baseline migrations; среди обязательных Core таблиц — Identity, Database Registry и `platform_audit_log`.
- Подключить production SecretProvider; текущий EnvironmentSecretProvider разрешён только local/test.
- Перевести Event Worker на Registry-resolved Tenant DB (Database — база данных) и Core Outbox.
- Реализовать cross-DB (Database — база данных) provisioning при регистрации организации.
- Перевести Membership deactivation/assignment workflow на Core Outbox + Tenant consumer, сохранив прежние назначения и ручное переназначение.
- После выполнения этих пунктов включать `CRYSTAL_CORE_DATABASE_URL`; пока это fail-closed gate, не переключатель для текущего запуска.

## Проверки и безопасность изменений

- Graphify использован для анализа зависимостей API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и поиска обращений Tenant services к Core User/Membership. Индекс старее локальных правок и не отражает текущее рабочее дерево; выводы сверены чтением актуальных исходников.
- Выполнена статическая проверка изменённых файлов чтением. Обнаружены и исправлены отсутствовавшие импорты в затронутых модулях (`uuid`, `Literal`, `datetime`, `Sequence`, `Annotated`).
- **Тесты, Ruff, mypy, compileall, Python-команды, npm (Node Package Manager — менеджер пакетов Node.js), Vite и сборки не запускались.**
- **Никакие процессы пользователя не запускались, не останавливались и не перезапускались.**
- **К БД не подключались; миграции не запускались; данные не изменялись.**
- Коммитов и reindex Graphify не выполнялось.

## Следующий пункт плана

После фиксации TDM (Tenant Database Manager — менеджер баз данных организаций)-3 перейти к TDM (Tenant Database Manager — менеджер баз данных организаций)-4: Core/Tenant baseline migrations и проверка независимых migration domains. До готовности baseline отдельный runtime не включать.
