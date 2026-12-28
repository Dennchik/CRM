from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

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
    dependencies: tuple[str, ...] = ()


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
            raise MigrationManifestError(
                f"Migration source for {manifest.revision_id} is missing"
            )
        if migration_checksum(migration_file) != manifest.checksum_sha256:
            raise MigrationManifestError(
                f"Migration checksum mismatch for {manifest.revision_id}"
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
        product_code="crm",
        schema_version="1.0.0",
        revision_id="crm_0001",
        source_file="0002_crm_product.py",
        checksum_sha256="4b661088be35f17f87a193f3ef23081d056bc1f4db7cfdcb11786dd75ca54132",
    ),
    ProductMigrationManifest(
        product_code="tasks",
        schema_version="1.0.0",
        revision_id="tasks_0001",
        source_file="0003_tasks_product.py",
        checksum_sha256="58eab4adb6bcbffd1f93518964ef2ff382ffb40ea9b9ba057d42aa03e453ada6",
        dependencies=("crm",),
    ),
    ProductMigrationManifest(
        product_code="warehouse",
        schema_version="1.0.0",
        revision_id="warehouse_0001",
        source_file="0004_warehouse_product.py",
        checksum_sha256="d93f99a53e6f427b3ae64acbbb3eb4a8d291e8df43c8edc302155de266d7d131",
        dependencies=("crm",),
    ),
)


def validate_release_product_migrations(
    *,
    migration_root: Path,
    available_revisions: set[str],
) -> tuple[ProductMigrationManifest, ...]:
    """Validate all shipped product revisions before an installation or upgrade."""
    return validate_product_migrations(
        PRODUCT_MIGRATION_MANIFESTS,
        available_revisions=available_revisions,
        migration_root=migration_root,
    )
