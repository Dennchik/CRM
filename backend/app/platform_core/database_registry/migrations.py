from __future__ import annotations

import ast
import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from app.platform_core.product_registry.contracts import ProductManifest

_PRODUCT_CODE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_REVISION_ID = re.compile(r"^[A-Za-z0-9_]{1,32}$")
_SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
_SHA256 = re.compile(r"^[a-f0-9]{64}$")


@dataclass(frozen=True, slots=True)
class ProductMigrationManifest:
    """Trusted, release-bound migration declaration for one product."""

    product_code: str
    schema_version: str
    revision_id: str
    source_file: str
    checksum_sha256: str
    branch_label: str
    dependencies: tuple[str, ...] = ()
    ancestor_checksums: tuple[tuple[str, str], ...] = ()


class MigrationManifestError(RuntimeError):
    pass


def migration_checksum(path: Path) -> str:
    """Calculate the immutable source checksum used by the release manifest."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_product_migrations(
    manifests: Iterable[ProductMigrationManifest],
    *,
    available_revisions: set[str],
    migration_root: Path,
) -> tuple[ProductMigrationManifest, ...]:
    """Validate trusted migration files and return dependency order."""
    by_product: dict[str, ProductMigrationManifest] = {}
    revision_owners: dict[str, str] = {}
    for manifest in manifests:
        if not _PRODUCT_CODE.fullmatch(manifest.product_code):
            raise MigrationManifestError("Invalid product code in migration manifest")
        if not _REVISION_ID.fullmatch(manifest.revision_id):
            raise MigrationManifestError("Invalid Alembic revision id in migration manifest")
        if not _REVISION_ID.fullmatch(manifest.branch_label):
            raise MigrationManifestError("Invalid Alembic branch label in migration manifest")
        if not _SEMVER.fullmatch(manifest.schema_version):
            raise MigrationManifestError("Invalid schema version in product migration manifest")
        if manifest.revision_id in revision_owners:
            raise MigrationManifestError(
                f"Revision {manifest.revision_id} is claimed by multiple products"
            )
        revision_owners[manifest.revision_id] = manifest.product_code
        if not _SHA256.fullmatch(manifest.checksum_sha256):
            raise MigrationManifestError("Invalid migration checksum in product manifest")
        if manifest.product_code in by_product:
            raise MigrationManifestError(
                f"Duplicate migration manifest for {manifest.product_code}"
            )
        if manifest.revision_id not in available_revisions:
            raise MigrationManifestError(
                f"Migration revision {manifest.revision_id} is not present in this release"
            )

        relative_source = Path(manifest.source_file)
        if relative_source.is_absolute() or ".." in relative_source.parts:
            raise MigrationManifestError("Migration source path escapes the trusted migration root")
        migration_file = migration_root / relative_source
        if not migration_file.is_file():
            raise MigrationManifestError(f"Migration source for {manifest.revision_id} is missing")
        if migration_checksum(migration_file) != manifest.checksum_sha256:
            raise MigrationManifestError(f"Migration checksum mismatch for {manifest.revision_id}")
        for ancestor_source, checksum in manifest.ancestor_checksums:
            ancestor = (migration_root / ancestor_source).resolve(strict=True)
            if not ancestor.is_relative_to(migration_root.resolve(strict=True)):
                raise MigrationManifestError("Ancestor migration escapes the trusted root")
            if migration_checksum(ancestor) != checksum:
                raise MigrationManifestError(
                    f"Ancestor migration checksum mismatch: {ancestor_source}"
                )
        by_product[manifest.product_code] = manifest

    ordered: list[ProductMigrationManifest] = []
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(product_code: str) -> None:
        if product_code in visiting:
            raise MigrationManifestError(
                f"Product migration dependency cycle detected at {product_code}"
            )
        if product_code in visited:
            return
        manifest = by_product[product_code]
        visiting.add(product_code)
        for dependency in manifest.dependencies:
            if dependency not in by_product:
                raise MigrationManifestError(
                    f"Missing migration dependency {dependency} for {product_code}"
                )
            visit(dependency)
        visiting.remove(product_code)
        visited.add(product_code)
        ordered.append(manifest)

    for code in sorted(by_product):
        visit(code)
    return tuple(ordered)


# Product-owned schema revisions. Paths are relative to migrations_tenant/versions.
PRODUCT_MIGRATION_MANIFESTS = (
    ProductMigrationManifest(
        product_code="messenger",
        schema_version="1.1.0",
        revision_id="messenger_0002",
        source_file="0010_messenger_channels.py",
        checksum_sha256="3cd2a0b7b1e09ee0da6ce86e0d61f87ea2c437dcafa961f47e781e41a523a1c8",
        branch_label="product_messenger",
        ancestor_checksums=(
            (
                "0009_messenger_product.py",
                "49f242089a4fc7192e6439be86b975f1484821ea41816921708ad22d3baf349d",
            ),
        ),
    ),
    ProductMigrationManifest(
        product_code="crm",
        schema_version="1.0.0",
        revision_id="crm_0001",
        source_file="0002_crm_product.py",
        checksum_sha256="4b661088be35f17f87a193f3ef23081d056bc1f4db7cfdcb11786dd75ca54132",
        branch_label="product_crm",
    ),
    ProductMigrationManifest(
        product_code="tasks",
        schema_version="1.3.0",
        revision_id="tasks_0004",
        source_file="0008_project_workspace.py",
        checksum_sha256="a0c51e7ccdbd3885f8a121e2d08822ac3082eb93fa4cfb59dcddc65dcd921e60",
        branch_label="product_tasks",
        dependencies=("crm",),
        ancestor_checksums=(
            (
                "0007_task_attention.py",
                "9017a546495a6dfc93c8ddc5231f2ffc295a37ba1857889d0450ac8a7f3421e8",
            ),
            (
                "0006_task_timeline.py",
                "1cb8ebcae22d96472280269178496d090f97c38523be0f4931cf6fc79b618301",
            ),
            (
                "0003_tasks_product.py",
                "58eab4adb6bcbffd1f93518964ef2ff382ffb40ea9b9ba057d42aa03e453ada6",
            ),
        ),
    ),
    ProductMigrationManifest(
        product_code="warehouse",
        schema_version="1.1.0",
        revision_id="warehouse_0002",
        source_file="0005_warehouse_stock.py",
        checksum_sha256="d65e159b7ffd7896240e9efd8307065ef2b55e6d01893dfef9aa6cbb98738276",
        branch_label="product_warehouse",
        ancestor_checksums=(
            (
                "0004_warehouse_product.py",
                "d93f99a53e6f427b3ae64acbbb3eb4a8d291e8df43c8edc302155de266d7d131",
            ),
        ),
    ),
)


def discover_tenant_migration_revisions(migration_root: Path) -> set[str]:
    """Read revision identifiers from the trusted release's explicit Alembic files."""
    revisions: set[str] = set()
    for source in migration_root.glob("*.py"):
        if source.name in {"__init__.py", "env.py"}:
            continue
        content = source.read_text(encoding="utf-8")
        match = re.search(r"^revision:\s*str\s*=\s*['\"]([^'\"]+)['\"]", content, re.MULTILINE)
        if match:
            revisions.add(match.group(1))
    return revisions


def validate_release_product_migrations(
    *,
    migration_root: Path,
    available_revisions: set[str] | None = None,
) -> tuple[ProductMigrationManifest, ...]:
    """Validate release checksums, Alembic ancestry and product dependency order."""
    available = (
        available_revisions
        if available_revisions is not None
        else discover_tenant_migration_revisions(migration_root)
    )
    ordered = validate_product_migrations(
        PRODUCT_MIGRATION_MANIFESTS,
        available_revisions=available,
        migration_root=migration_root,
    )
    by_product = {item.product_code: item for item in ordered}
    for manifest in ordered:
        source = (migration_root / manifest.source_file).resolve(strict=True)
        root = migration_root.resolve(strict=True)
        if not source.is_relative_to(root):
            raise MigrationManifestError("Migration source resolves outside the trusted root")
        content = source.read_text(encoding="utf-8")
        revision_match = re.search(
            r"^revision:\s*str\s*=\s*['\"]([^'\"]+)['\"]",
            content,
            re.MULTILINE,
        )
        if revision_match is None or revision_match.group(1) != manifest.revision_id:
            raise MigrationManifestError(
                f"Revision declaration does not match manifest for {manifest.product_code}"
            )
        ancestors = applied_tenant_revisions((manifest.revision_id,), migration_root=migration_root)
        if "tenant_0001" not in ancestors or any(
            by_product[dependency].revision_id not in ancestors
            for dependency in manifest.dependencies
        ):
            raise MigrationManifestError(
                f"Alembic ancestry mismatch for product {manifest.product_code}"
            )
        branch_roots = []
        for candidate in migration_root.glob("*.py"):
            declarations = _migration_declarations(candidate)
            labels = declarations.get("branch_labels")
            if isinstance(labels, str):
                labels = (labels,)
            if (
                declarations.get("revision") in ancestors
                and isinstance(labels, tuple)
                and manifest.branch_label in labels
            ):
                branch_roots.append(declarations["revision"])
        if len(branch_roots) != 1:
            raise MigrationManifestError(
                f"Alembic branch label mismatch for product {manifest.product_code}"
            )
    return ordered


def get_product_migration_manifest(
    product_code: str,
    *,
    migration_root: Path,
) -> ProductMigrationManifest:
    """Return one product's declaration only after validating the whole release."""
    manifests = validate_release_product_migrations(migration_root=migration_root)
    for manifest in manifests:
        if manifest.product_code == product_code:
            return manifest
    raise MigrationManifestError(f"No schema migration is declared for product {product_code}")


def registration_product_migrations(
    products: Iterable[ProductManifest], *, migration_root: Path
) -> tuple[ProductMigrationManifest, ...]:
    """Проверяет схемы стартовых продуктов до выполнения любых миграций."""
    selected = {
        product.product_code: product
        for product in products
        if product.default_entitlement and product.default_install
    }
    if not selected:
        raise MigrationManifestError("Каталог стартовых продуктов не инициализирован.")
    migrations = validate_release_product_migrations(migration_root=migration_root)
    by_code = {item.product_code: item for item in migrations}
    for code, product in selected.items():
        migration = by_code.get(code)
        dependencies = {
            dependency.code
            for dependency in product.dependencies
            if dependency.kind == "product" and dependency.required
        }
        if (
            migration is None
            or migration.schema_version != product.version
            or set(migration.dependencies) != dependencies
            or not dependencies.issubset(selected)
            or (
                product.default_activate
                and any(not selected[dependency].default_activate for dependency in dependencies)
            )
        ):
            raise MigrationManifestError(
                f"Стартовая схема или зависимости продукта {code} не согласованы с manifest."
            )
    return tuple(item for item in migrations if item.product_code in selected)


def _migration_declarations(source: Path) -> dict[str, object]:
    declarations = {}
    for node in ast.parse(source.read_text(encoding="utf-8-sig"), filename=str(source)).body:
        if (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.value is not None
        ):
            name, value = node.target.id, node.value
        elif (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        ):
            name, value = node.targets[0].id, node.value
        else:
            continue
        if name in {"revision", "down_revision", "branch_labels"}:
            declarations[name] = ast.literal_eval(value)
    return declarations


def applied_tenant_revisions(
    recorded_heads: Iterable[str], *, migration_root: Path
) -> frozenset[str]:
    """Восстанавливает применённые предки heads для безопасного повторения provisioning."""
    parents: dict[str, tuple[str, ...]] = {}
    for source in migration_root.glob("*.py"):
        declarations = _migration_declarations(source)
        revision = declarations.get("revision")
        if not isinstance(revision, str):
            continue
        if revision in parents:
            raise MigrationManifestError(f"Повтор ревизии в релизе: {revision}")
        parent = declarations.get("down_revision")
        if parent is None:
            parents[revision] = ()
        elif isinstance(parent, str):
            parents[revision] = (parent,)
        elif isinstance(parent, tuple) and all(isinstance(item, str) for item in parent):
            parents[revision] = parent
        else:
            raise MigrationManifestError(f"Некорректный родитель ревизии: {revision}")

    applied: set[str] = set()
    visiting: set[str] = set()

    def visit(revision: str) -> None:
        if revision in visiting:
            raise MigrationManifestError(f"Цикл миграций: {revision}")
        if revision in applied:
            return
        if revision not in parents:
            raise MigrationManifestError(f"Неизвестная ревизия Tenant DB: {revision}")
        visiting.add(revision)
        for parent_revision in parents[revision]:
            visit(parent_revision)
        visiting.remove(revision)
        applied.add(revision)

    for head in recorded_heads:
        visit(head)
    return frozenset(applied)
