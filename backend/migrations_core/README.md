# Platform Core migrations

Независимая Alembic-цепочка Platform Core. Использует только `CRYSTAL_CORE_DATABASE_URL` и отдельную таблицу версии `alembic_version_core`. Baseline revision `core_0001` создаёт Identity, Database Registry, Platform Audit и durable TDM operation ledger. Применять только к отдельной пустой Core DB после отдельного разрешения; существующую `crystal_crm` не затрагивать. Legacy chain остаётся в `migrations/` до отдельного cutover.
