"""Проверки регистрации TDM без PostgreSQL и общих миграционных фикстур."""

import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import AsyncMock
from uuid import uuid4

from app.platform_core.database_registry.migrations import (
    MigrationManifestError,
    applied_tenant_revisions,
    registration_product_migrations,
)
from app.platform_core.database_registry.registration import provision_registration
from app.platform_core.product_registry.manifests import (
    CRM_MANIFEST,
    TASKS_MANIFEST,
    WAREHOUSE_MANIFEST,
)

if TYPE_CHECKING:
    from app.platform_core.database_registry.lifecycle import TenantDatabaseLifecycleService
    from app.platform_core.database_registry.models import DatabaseCluster, TenantDatabasePlacement
    from app.platform_core.database_registry.provisioner import TenantDatabaseProvisioner

MIGRATION_ROOT = Path(__file__).resolve().parents[1] / "migrations_tenant" / "versions"
PRODUCTS = (CRM_MANIFEST, TASKS_MANIFEST, WAREHOUSE_MANIFEST)


class RegistrationMigrationTests(unittest.TestCase):
    def test_warehouse_release_keeps_immutable_baseline_ancestry(self) -> None:
        from app.platform_core.database_registry.migrations import (
            validate_release_product_migrations,
        )

        manifests = validate_release_product_migrations(migration_root=MIGRATION_ROOT)
        warehouse = next(item for item in manifests if item.product_code == "warehouse")
        self.assertEqual(warehouse.revision_id, "warehouse_0002")
        self.assertEqual(warehouse.dependencies, ())
        self.assertIn(
            "warehouse_0001",
            applied_tenant_revisions((warehouse.revision_id,), migration_root=MIGRATION_ROOT),
        )

    def test_modified_historical_warehouse_migration_is_rejected(self) -> None:
        from app.platform_core.database_registry.migrations import (
            validate_release_product_migrations,
        )

        with TemporaryDirectory() as directory:
            root = Path(directory)
            for source in MIGRATION_ROOT.glob("*.py"):
                (root / source.name).write_bytes(source.read_bytes())
            ancestor = root / "0004_warehouse_product.py"
            ancestor.write_bytes(ancestor.read_bytes() + b"\n# changed\n")
            with self.assertRaises(MigrationManifestError):
                validate_release_product_migrations(migration_root=root)

    def test_default_schemas_follow_dependencies_and_exclude_warehouse(self) -> None:
        migrations = registration_product_migrations(PRODUCTS, migration_root=MIGRATION_ROOT)
        self.assertEqual([item.product_code for item in migrations], ["crm", "tasks"])

    def test_empty_registry_fails_closed(self) -> None:
        with self.assertRaises(MigrationManifestError):
            registration_product_migrations((), migration_root=MIGRATION_ROOT)

    def test_missing_default_dependency_is_rejected(self) -> None:
        with self.assertRaises(MigrationManifestError):
            registration_product_migrations((TASKS_MANIFEST,), migration_root=MIGRATION_ROOT)

    def test_manifest_version_mismatch_is_rejected(self) -> None:
        with self.assertRaises(MigrationManifestError):
            registration_product_migrations(
                (replace(CRM_MANIFEST, version="2.0.0"), TASKS_MANIFEST),
                migration_root=MIGRATION_ROOT,
            )

    def test_active_product_requires_active_default_dependency(self) -> None:
        with self.assertRaises(MigrationManifestError):
            registration_product_migrations(
                (replace(CRM_MANIFEST, default_activate=False), TASKS_MANIFEST),
                migration_root=MIGRATION_ROOT,
            )

    def test_later_head_includes_baseline_and_crm_for_provision_retry(self) -> None:
        self.assertEqual(
            applied_tenant_revisions(("tasks_0001",), migration_root=MIGRATION_ROOT),
            {"tenant_0001", "crm_0001", "tasks_0001"},
        )

    def test_sibling_branch_is_not_treated_as_installed(self) -> None:
        applied = applied_tenant_revisions(("tasks_0001",), migration_root=MIGRATION_ROOT)
        self.assertNotIn("warehouse_0001", applied)

    def test_both_heads_preserve_all_applied_branches(self) -> None:
        self.assertEqual(
            applied_tenant_revisions(
                ("tasks_0001", "warehouse_0001"), migration_root=MIGRATION_ROOT
            ),
            {"tenant_0001", "crm_0001", "tasks_0001", "warehouse_0001"},
        )

    def test_unknown_database_revision_fails_closed(self) -> None:
        with self.assertRaises(MigrationManifestError):
            applied_tenant_revisions(("unknown_revision",), migration_root=MIGRATION_ROOT)

    def test_cycle_is_rejected(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.py").write_text(
                "revision: str = 'a'\ndown_revision: str = 'b'\n", encoding="utf-8"
            )
            (root / "b.py").write_text(
                "revision: str = 'b'\ndown_revision: str = 'a'\n", encoding="utf-8"
            )
            with self.assertRaises(MigrationManifestError):
                applied_tenant_revisions(("a",), migration_root=root)


class RegistrationOrderTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.calls: list[str] = []

        async def baseline(*_args: object) -> SimpleNamespace:
            self.calls.append("baseline")
            return SimpleNamespace(database_created=True)

        async def products(*_args: object) -> frozenset[str]:
            self.calls.append("products")
            return frozenset({"crm", "tasks"})

        async def seed(*_args: object, **_kwargs: object) -> dict[str, object]:
            self.calls.append("seed")
            return {"tenant_seeded": True}

        self.provisioner = SimpleNamespace(
            provision=AsyncMock(side_effect=baseline),
            provision_registration_products=AsyncMock(side_effect=products),
        )
        self.lifecycle = SimpleNamespace(seed_registration=AsyncMock(side_effect=seed))
        self.cluster = SimpleNamespace()
        self.placement = SimpleNamespace()
        self.owner_id = uuid4()

    async def run_registration(self) -> dict[str, object]:
        return await provision_registration(
            cast("TenantDatabaseProvisioner", self.provisioner),
            cast("TenantDatabaseLifecycleService", self.lifecycle),
            cast("DatabaseCluster", self.cluster),
            cast("TenantDatabasePlacement", self.placement),
            owner_user_id=self.owner_id,
        )

    async def test_seed_runs_only_after_baseline_and_default_schemas(self) -> None:
        result = await self.run_registration()
        self.assertEqual(self.calls, ["baseline", "products", "seed"])
        self.assertEqual(result["installed_products"], ["crm", "tasks"])
        self.lifecycle.seed_registration.assert_awaited_once_with(
            self.cluster,
            self.placement,
            owner_user_id=self.owner_id,
            schema_ready_product_codes=frozenset({"crm", "tasks"}),
        )

    async def test_baseline_failure_prevents_product_migrations_and_seed(self) -> None:
        self.provisioner.provision.side_effect = RuntimeError("baseline failed")
        with self.assertRaises(RuntimeError):
            await self.run_registration()
        self.provisioner.provision_registration_products.assert_not_awaited()
        self.lifecycle.seed_registration.assert_not_awaited()

    async def test_product_migration_failure_prevents_seed(self) -> None:
        self.provisioner.provision_registration_products.side_effect = RuntimeError("schema failed")
        with self.assertRaises(RuntimeError):
            await self.run_registration()
        self.lifecycle.seed_registration.assert_not_awaited()

    async def test_seed_failure_is_propagated_to_worker(self) -> None:
        self.lifecycle.seed_registration.side_effect = RuntimeError("seed failed")
        with self.assertRaises(RuntimeError):
            await self.run_registration()


if __name__ == "__main__":
    unittest.main()
