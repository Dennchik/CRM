# Отчёт TDM-4 — Product Registry migration workflow

**Дата:** 28.12.2026  
**Результат:** ProductMigrationManifest подключён к installation/upgrade workflow; TDM worker выполняет продуктовые migration operations. TDM-4 остаётся [~].

## Что реализовано

### Release-bound ProductMigrationManifest

В `app/platform_core/database_registry/migrations.py`:

- Добавлены branch labels для CRM, Tasks и Warehouse.
- Добавлено обнаружение revision IDs из файлов текущего Tenant release.
- Release validator проверяет SHA-256, source path containment (включая resolved path), revision ID, branch label, Alembic `down_revision`, schema version и product dependency order.
- Product Registry и worker получают конкретную декларацию только после проверки всего набора product manifests.

### Product Registry installation/upgrade

В `app/modules/product_registry/service.py`:

- `install_product()` валидирует migration manifest до изменения состояния продукта.
- Проверяются entitlement, обязательные активные зависимости и готовое Tenant DB placement.
- В Core DB ставится durable operation типа `migrate`; в Tenant DB запись переводится в `installing`.
- Добавлен `upgrade_product()`: сохраняет прежний lifecycle status и manifest до успешного применения новой схемы.
- Операция не принимается, если нет отдельной Core DB, ready placement или включённого TDM worker.
- Legacy monolithic режим сохраняет совместимый bootstrap/installation, поскольку его product schema уже управляется legacy Alembic chain; schema upgrade через новый TDM workflow в legacy режиме закрыт. В Core/Tenant режиме bootstrap выдаёт entitlement, но не отмечает продукт установленным до применения product revision.

API: добавлен маршрут `POST /organizations/current/products/{product_code}/upgrade`; install теперь использует отдельную Core session для постановки durable operation.

### TDM worker и provisioner

- Worker claim-ит `provision` и product `migrate` operations.
- Worker повторно проверяет trusted ProductManifest, manifest digest, migration revision, branch label, schema version и dependencies.
- Перед миграцией проверяется `TenantDatabaseIdentity` для tenant/placement.
- Alembic запускается с migration credentials и отдельным `CRYSTAL_TENANT_DATABASE_URL`.
- CRM применяется по `crm_0001`; Tasks — по `product_tasks@head`; Warehouse — по `product_warehouse@head`. Это сохраняет независимость product heads и не устанавливает другие продукты.
- После проверки целевой revision runtime role финализирует TenantProductInstallation, audit и Outbox одной Tenant-транзакцией.
- Terminal failure компенсируется: новая незавершённая установка удаляется; при upgrade восстанавливается предыдущий lifecycle status. Повторный запуск после успешной миграции идемпотентен.

## Статические проверки

- Проверены source declarations трёх миграций: revision ID, down_revision и branch label соответствуют manifest.
- Проверено наличие всех связующих участков: validator → Product Registry install/upgrade → Core operation enqueue → worker claim/dispatch → branch Alembic upgrade → Tenant Registry finalization.
- Ранее рассчитанные SHA-256 product revisions не менялись и остаются закреплёнными в declarations.
- Graphify использован для анализа исходной архитектуры и зависимостей Product Registry/TDM. Индекс не подтверждает незакоммиченные локальные изменения; финальная проверка выполнена чтением актуальных файлов через Desktop Commander.

## Что не выполнялось

- Alembic revisions не запускались и не применялись.
- Core DB, Tenant DB и `crystal_crm` не подключались.
- Tenant DB не создавались; данные не переносились.
- Pytest, Ruff, mypy, compileall, Python/CLI-команды и сборки не запускались.
- Пользовательские процессы не запускались, не останавливались и не перезапускались.
- Git commit не создавался.

## Оставшиеся задачи TDM-4

1. Production Managed SecretProvider adapter.
2. Обработчики TDM operation types validate, backup, restore, move и decommission.
3. Согласованные cross-DB workflows для registration и Membership deactivation.
4. После отдельного разрешения — миграционная проверка на изолированной тестовой базе.

TDM-5 не начинался.

## Изменённые файлы

### Backend

- `backend/app/platform_core/database_registry/migrations.py`
- `backend/app/platform_core/database_registry/provisioner.py`
- `backend/app/platform_core/database_registry/worker.py`
- `backend/app/modules/product_registry/service.py`
- `backend/app/api/v1/endpoints/product_registry.py`

### Документация

- `backend/migrations_tenant/README.md`
- `backend/migrations_tenant/versions/README.md`
- `Instructions/№ 01 — План работ Crystal Platform — 2026-12-28.md`
- `Instructions/Проект Tenant Database Manager Crystal Platform.md`
- `Instructions/_archive/2026-12-28/Отчёт TDM-4 — Product Registry migration workflow — 2026-12-28.md`
