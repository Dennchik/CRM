# Отчёт TDM-4 — Tenant baseline и продуктовые миграции

**Дата:** 28.12.2026  
**Результат:** подготовлены Tenant baseline и отдельные product migration revisions. TDM-4 остаётся частично завершённым.

## Что подготовлено

### Migration domains

- Core domain: существующая baseline revision `core_0001` — 8 Core ORM-таблиц.
- Tenant domain: создана baseline revision `tenant_0001` — 14 общих Tenant-таблиц.
- CRM: revision `crm_0001` — 11 таблиц.
- Tasks: revision `tasks_0001` — 6 таблиц; зависит от CRM.
- Warehouse: revision `warehouse_0001` — 2 таблицы; зависит от CRM и Relationship Service из Tenant baseline. Продукт остаётся optional.

Все 33 актуальные Tenant ORM-таблицы распределены между baseline и тремя product revisions. Миграции — явные Alembic snapshots с описанием колонок, типов, nullable, server defaults, PK/FK/unique/check constraints и индексов. Динамический `TenantBase.metadata.create_all()` не используется.

### Product migration manifests

В `app/platform_core/database_registry/migrations.py` добавлены release-bound declarations для CRM, Tasks и Warehouse. Указаны schema versions, revision IDs, source paths, SHA-256 checksums и зависимости.

Проверка контрольных сумм по фактическому содержимому всех трёх файлов прошла: значения в declarations совпадают с SHA-256 файлов.

### Provisioning

Provisioner теперь применяет только `tenant_0001`. Он не устанавливает CRM/Tasks/Warehouse автоматически и не использует неоднозначный `upgrade head`, поскольку продуктовые revisions образуют несколько heads. Проверка результата миграции допускает несколько записей в `alembic_version_tenant`.

## Статические проверки

- Tenant ORM и migration snapshots: 33/33 таблицы совпали; лишних и отсутствующих таблиц нет.
- Tenant columns: наборы колонок по всем 33 таблицам совпали с актуальными ORM-моделями.
- Core ORM и baseline: 8/8 таблиц и наборы колонок совпали.
- Проверены наборы check/FK/unique constraints и индексов; column-level FK из Event ORM представлены эквивалентными именованными FK constraints в snapshot.
- Проверены revision IDs, down_revision dependencies, отсутствие повторных table creates и отсутствие динамического metadata create.
- Проверены SHA-256 checksums всех product migration files.
- Graphify использован для поиска TenantBase и связей моделей. Индекс был старше локальных правок; финальная сверка выполнена по текущим файлам через Desktop Commander.

## Что не выполнялось

- Alembic revisions не запускались и не применялись.
- Core DB, Tenant DB и `crystal_crm` не подключались.
- Tenant databases не создавались; данные не переносились.
- Pytest, Ruff, mypy, compileall, Python/CLI-команды и сборки не запускались.
- Пользовательские процессы не запускались, не останавливались и не перезапускались.
- Git commit не создавался.

## Оставшиеся задачи TDM-4

1. Подключить ProductMigrationManifest validation к product installation/upgrade workflow.
2. Реализовать production managed SecretProvider.
3. Подготовить обработчики TDM operation types migrate/validate/backup/restore/move/decommission.
4. После отдельного разрешения провести проверку Core/Tenant/product migrations на изолированной тестовой базе.

К TDM-5 не переходили.

## Изменённые файлы

### Новые migration revisions

- `backend/migrations_tenant/versions/0001_tenant_baseline.py`
- `backend/migrations_tenant/versions/0002_crm_product.py`
- `backend/migrations_tenant/versions/0003_tasks_product.py`
- `backend/migrations_tenant/versions/0004_warehouse_product.py`

### Backend

- `backend/app/platform_core/database_registry/migrations.py`
- `backend/app/platform_core/database_registry/provisioner.py`

### Документация

- `backend/migrations_tenant/README.md`
- `backend/migrations_tenant/versions/README.md`
- `Instructions/Проект Tenant Database Manager Crystal Platform.md`
- `Instructions/№ 01 — План работ Crystal Platform — 2026-12-28.md`
- `Instructions/_archive/2026-12-28/Отчёт TDM-4 — Tenant baseline и продуктовые миграции — 2026-12-28.md`
