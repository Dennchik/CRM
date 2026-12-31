# Отчёт — TDM (Tenant Database Manager — менеджер баз данных организаций)-2: Database Registry и Tenant Engine Pool

**Дата:** 28.12.2026  
**Результат:** реализован базовый Core Registry/Resolver/Pool слой; к API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и worker он пока не подключён.

## Реализовано

- Core ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) models: `DatabaseCluster` и `TenantDatabasePlacement`.
- Read-only lookup готового tenant placement с fail-closed поведением.
- `SecretProvider` protocol и `DatabaseCredentials` с исключением пароля из repr.
- `EnvironmentSecretProvider` для local/test only; production/staging блокируются.
- Сборка `postgresql+asyncpg` URL (Uniform Resource Locator — адрес ресурса в сети) из cluster/placement/secret без хранения connection URL (Uniform Resource Locator — адрес ресурса в сети).
- `TenantDatabaseResolver`: Core lookup → освобождение Core session → secret resolution → Tenant Engine pool.
- `TenantEnginePoolManager`: bounded LRU (Least Recently Used — алгоритм вытеснения давно не использовавшегося элемента)/TTL (Time To Live — срок действия или хранения значения), versioned cache key, stale pool invalidation, idle eviction, tenant invalidation и disposal.
- Отдельная Core Engine/AsyncSession factory на `CRYSTAL_CORE_DATABASE_URL`.
- Configurable pool limits в `Settings`.
- Добавлены unit tests для секретов, URL (Uniform Resource Locator — адрес ресурса в сети) masking, cache reuse/version rotation и tenant mismatch.

## Изменённые и созданные файлы

- `backend/app/platform_core/database_registry/__init__.py`
- `backend/app/platform_core/database_registry/models.py`
- `backend/app/platform_core/database_registry/ports.py`
- `backend/app/platform_core/database_registry/secrets.py`
- `backend/app/platform_core/database_registry/connection.py`
- `backend/app/platform_core/database_registry/service.py`
- `backend/app/platform_core/database_registry/resolver.py`
- `backend/app/platform_core/database_registry/pool.py`
- `backend/app/core/core_database.py`
- `backend/app/core/config.py`
- `backend/app/db/metadata.py`
- `backend/tests/test_database_registry.py`
- `Instructions/№ 01 — План работ Crystal Platform — 2026-12-28.md`
- `Instructions/Архитектура ядра Crystal Platform.md`
- `Instructions/Проект Tenant Database Manager Crystal Platform.md`

## Ограничения и проверки

- Resolver ещё не подключён к FastAPI dependencies, API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) endpoints, worker и lifespan.
- Provisioning и managed production SecretProvider не реализованы.
- Core/Tenant baseline revisions не созданы; Core/Tenant DB (Database — база данных) не подключались.
- Тесты добавлены, но не запускались. Не запускались Python, pytest, Ruff, mypy, compileall и другие процессы.
- Основная `crystal_crm` не затрагивалась; миграции не запускались.

## Следующий этап

TDM (Tenant Database Manager — менеджер баз данных организаций)-3 — разделение Core/Tenant API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) dependencies и сервисных транзакций, маршрутизация по verified TenantContext, адаптация worker и удаление shared AsyncSession из tenant request path.
