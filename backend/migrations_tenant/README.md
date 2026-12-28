# Tenant migrations

Независимая Alembic-цепочка Tenant DB. Использует только `CRYSTAL_TENANT_DATABASE_URL` и отдельную таблицу версии `alembic_version_tenant`. Не запускать до создания и проверки Tenant baseline revision на отдельной целевой базе. Legacy chain остаётся в `migrations/` до отдельного cutover.
