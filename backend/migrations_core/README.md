# Platform Core migrations

Независимая Alembic-цепочка Platform Core. Использует только `CRYSTAL_CORE_DATABASE_URL` и отдельную таблицу версии `alembic_version_core`. Не запускать до создания и проверки Core baseline revision на отдельном целевом контуре. Legacy chain остаётся в `migrations/` до отдельного cutover.
