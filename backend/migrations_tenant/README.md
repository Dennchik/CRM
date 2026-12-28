# Tenant migrations

Независимая Alembic-цепочка Tenant DB. Использует только `CRYSTAL_TENANT_DATABASE_URL` и отдельную таблицу версии `alembic_version_tenant`. Legacy chain остаётся в `migrations/` до отдельного cutover.

## Migration domains

- `tenant_0001` — общая Tenant-инфраструктура: tenant database identity marker, tenant audit, tenant Outbox/Inbox/Delivery, membership-deactivation ledger, tenant-side Product Registry state и Relationship Service.
- `crm_0001` — CRM-owned таблицы; зависит от `tenant_0001`.
- `tasks_0001` — Tasks-owned таблицы; зависит от CRM (`crm_0001`), так как task records имеют tenant-scoped FK на сделки, компании, контакты и лиды.
- `warehouse_0001` — Warehouse-owned таблицы; зависит от CRM и общей Relationship Service из Tenant baseline. Warehouse не устанавливается автоматически.

Product revisions имеют независимые branch labels и могут быть применены по конкретной ветви. CRM применяется по `crm_0001`, Tasks — по `product_tasks@head`, Warehouse — по `product_warehouse@head`; это сохраняет другие product heads и не устанавливает optional products. В цепочке несколько product heads, поэтому `upgrade head` намеренно не используется. Provisioner применяет только `tenant_0001`. Product Registry installation/upgrade валидирует release-bound ProductMigrationManifest (SHA-256, revision ID, branch label, Alembic ancestry, schema version и product dependencies), создаёт durable Core `migrate` operation, а TDM worker выполняет branch migration и обновляет TenantProductInstallation только после успешной проверки revision.

## Safety

Baseline и product revisions — immutable explicit Alembic snapshots; они не вызывают `TenantBase.metadata.create_all()`. Не направлять эту цепочку на legacy/shared DB. Миграции не применяются автоматически к постоянным базам.
