
# Отчёт: TDM (Tenant Database Manager — менеджер баз данных организаций)-4 — provisioning и migration orchestration
Дата: 2026-12-28

## Статус

**TDM (Tenant Database Manager — менеджер баз данных организаций)-4: [~].** Core baseline revision и durable provisioning orchestration добавлены. Tenant baseline, product-specific migration revisions и production SecretProvider ещё отсутствуют, поэтому provisioning worker намеренно не запускается.

## Выполнено

1. Создана Core baseline revision core_0001 для Identity, Database Registry, Platform Audit и tenant_database_operations. Миграция рассчитана на отдельную пустую Core DB (Database — база данных) и не применялась.
2. Добавлена Core-модель TenantDatabaseOperation с idempotency key, operation state, retry schedule, lease, correlation ID (Identifier — идентификатор объекта или записи) и безопасными ошибками.
3. Реализованы enqueue/claim/heartbeat/complete/fail операции: повторный idempotency key проверяется на идентичность payload, конкурентный claim использует FOR UPDATE SKIP LOCKED, просроченные leases могут быть повторно захвачены, retry использует exponential backoff.
4. Создан local/test TDM (Tenant Database Manager — менеджер баз данных организаций) worker. Он обрабатывает provision, параллельно поддерживает heartbeat для каждой операции и фиксирует состояние операции и placement в Core DB (Database — база данных). Остальные operation types пока не обрабатываются.
5. Создан Tenant provisioner: идемпотентное создание PostgreSQL database под advisory lock, проверка владельца существующей базы, отдельные provisioning/migration/runtime credentials, отдельный Alembic subprocess, проверка schema revision и выдача runtime role ограниченных CRUD (Create, Read, Update, Delete — операции создания, чтения, изменения и удаления данных) grants.
6. Добавлена Tenant ORM-модель (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) TenantDatabaseIdentity — immutable marker tenant/placement/database instance. Provisioner проверяет marker и не принимает физическую базу, принадлежащую другому tenant или placement.
7. Добавлен ProductMigrationManifest validator: revision availability, source path containment, SHA-256 checksum и dependency ordering.
8. Обе online Alembic env получили transaction-scoped PostgreSQL advisory lock. В migration subprocess передаётся только Tenant DB (Database — база данных) URL (Uniform Resource Locator — адрес ресурса в сети); legacy и Core DB (Database — база данных) URL (Uniform Resource Locator — адрес ресурса в сети) удаляются из его environment.
9. Добавлены настройки и lifespan gate CRYSTAL_TDM_WORKER_ENABLED. Worker выключен по умолчанию, требует Core DB (Database — база данных), существующую Core schema, Tenant baseline и local/test SecretProvider. Production/staging остаются fail-closed.
10. Исправлены отсутствовавшие импорты asyncio в app/main.py, migrations_core/env.py и migrations_tenant/env.py.

## Изменённые и созданные файлы

### Core Database Registry / TDM (Tenant Database Manager — менеджер баз данных организаций)
- backend/app/platform_core/database_registry/models.py
- backend/app/platform_core/database_registry/operations.py — новый
- backend/app/platform_core/database_registry/migrations.py — новый
- backend/app/platform_core/database_registry/provisioner.py — новый
- backend/app/platform_core/database_registry/worker.py — новый
- backend/app/platform_core/database_registry/runtime.py

### Runtime и миграции
- backend/app/core/config.py
- backend/app/core/database.py
- backend/app/main.py
- backend/migrations_core/env.py
- backend/migrations_tenant/env.py
- backend/migrations_core/versions/0001_platform_core_baseline.py — новый
- backend/migrations_core/README.md
- backend/migrations_tenant/README.md

### План и техническая документация
- Instructions/№ 01 — План работ Crystal Platform — 2026-12-28.md
- Instructions/Проект Tenant Database Manager Crystal Platform.md

## Блокирующие задачи TDM (Tenant Database Manager — менеджер баз данных организаций)-4

- Создать полную Tenant baseline revision по актуальной TENANT_METADATA, включая tenant_database_identity и все tenant-owned модели. Использовать динамический metadata.create_all() в миграции вместо неизменяемого schema snapshot не стал.
- Создать отдельные trusted migration revisions для CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами), Tasks и Warehouse и привязать их к ProductMigrationManifest declarations/checksums.
- Подключить managed SecretProvider для provisioning/migration/runtime credentials.
- Подключить регистрацию организации к enqueue durable provisioning operation после готовности Core/Tenant cross-DB (Database — база данных) workflow.
- Добавить unit/integration tests для idempotency, lease recovery, retry, owner mismatch, identity marker, role separation и миграционного failure path.

Provisioning role, migration role и runtime role должны быть заранее созданы на PostgreSQL cluster с отдельными полномочиями. Код не создаёт роли автоматически. Provisioning role должен иметь право CREATE DATABASE и назначать владельцем migration role; migration role владеет Tenant DB (Database — база данных); runtime role получает только необходимые права работы приложения.

## Проверки и безопасность

- Graphify использован для анализа Database Registry, migration env, Product Registry и worker dependencies. Индекс отражает committed snapshot, но не последние незакоммиченные правки; локальное состояние сверялось чтением файлов.
- Статически просмотрены новые модели, Core baseline revision, Alembic env, worker, provisioner и настройки.
- **Тесты, Ruff, mypy, compileall, Python-команды, npm (Node Package Manager — менеджер пакетов Node.js), Vite и сборки не запускались.**
- **Core/Tenant DB (Database — база данных) не подключались. Миграции не применялись. Tenant DB (Database — база данных) не создавались. Данные не перемещались.**
- Пользовательские процессы не запускались и не останавливались. Коммитов не выполнялось.

## Следующая подзадача

Продолжить TDM (Tenant Database Manager — менеджер баз данных организаций)-4 с Tenant baseline: зафиксировать все таблицы, constraints, indexes, defaults и FK (Foreign Key — внешний ключ, связывающий записи таблиц) из TENANT_METADATA в immutable Alembic revision. После этого добавить product-specific migration revisions/manifests. Provisioning worker останется заблокированным до готовности этих файлов и отдельного разрешения на тестовую проверку.
