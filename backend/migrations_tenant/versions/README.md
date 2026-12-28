Tenant migration revisions are explicit, immutable schema snapshots. Do not replace them with runtime metadata reflection or `TenantBase.metadata.create_all()`.

- `0001_tenant_baseline.py` / `tenant_0001`: shared Tenant infrastructure.
- `0002_crm_product.py` / `crm_0001`: CRM product schema.
- `0003_tasks_product.py` / `tasks_0001`: Tasks product schema; depends on CRM.
- `0004_warehouse_product.py` / `warehouse_0001`: optional Warehouse product schema; depends on CRM and Tenant Relationship Service.

The Tenant chain intentionally has multiple product heads. CRM uses `crm_0001`; Tasks uses `product_tasks@head`; Warehouse uses `product_warehouse@head` so installing one optional product does not apply another product's branch. Product Registry installation/upgrade must validate the release-bound ProductMigrationManifest before enqueuing the Core TDM `migrate` operation. Never use an ambiguous `upgrade head`, never point these migrations at the legacy shared database, and do not apply them to a persistent database without separate approval.
