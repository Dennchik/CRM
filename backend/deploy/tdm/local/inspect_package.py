"""Проверка файлов локального стенда без запуска служб и чтения секретов."""

import json
import shutil
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
PROJECT = "crystal-p4"
DATABASE = "crystal_core_tdm_isolated"


def validate_package(document: dict[str, Any]) -> None:
    if document.get("name") != PROJECT:
        raise ValueError("unexpected_project")
    if document.get("networks") != {"isolated": {"internal": True}}:
        raise ValueError("isolated_network_required")
    services = document.get("services", {})
    volumes = document.get("volumes", {})
    if not volumes or any(value != {} for value in volumes.values()):
        raise ValueError("project_scoped_volumes_required")
    if set(services) != {
        "copy-private",
        "core-db",
        "tenant-db",
        "vault",
        "storage",
        "api",
        "worker",
        "migrator",
    }:
        raise ValueError("unexpected_services")
    images = {
        "core-db": "postgres:18.7-trixie",
        "tenant-db": "postgres:18.7-trixie",
        "copy-private": "postgres:18.7-trixie",
        "vault": "hashicorp/vault:2.2.3",
        "storage": "rustfs/rustfs:1.1.0",
        "api": "crystal-p4-backend:local",
        "worker": "crystal-p4-backend:local",
        "migrator": "crystal-p4-backend:local",
    }
    for name, service in services.items():
        if service.get("image") != images[name]:
            raise ValueError("unexpected_image")
        if service.get("privileged") or service.get("network_mode") == "host":
            raise ValueError("host_access_forbidden")
        for port in service.get("ports", []):
            if not port.startswith("127.0.0.1:"):
                raise ValueError("loopback_binding_required")
        for mount in service.get("volumes", []):
            source = mount.split(":")[0]
            if source.startswith("/") or ".." in Path(source).parts or "docker.sock" in mount:
                raise ValueError("external_mount_forbidden")
            if source not in volumes and not source.startswith("./"):
                raise ValueError("external_mount_forbidden")
    if services["core-db"]["environment"].get("POSTGRES_DB") != DATABASE:
        raise ValueError("isolated_core_required")
    for role in ("api", "worker"):
        service = services[role]
        if service.get("env_file") != [f"./state/{role}.env"]:
            raise ValueError("separate_environment_required")
        mounts = service.get("volumes", [])
        if mounts != ["trust:/home/crystal/.postgresql:ro", f"{role}-identity:/run/identity:ro"]:
            raise ValueError("application_secret_scope_violation")
        if service.get("build", {}).get("context") != "../../..":
            raise ValueError("unexpected_build_context")
    storage = services["storage"]["environment"]
    if (
        storage.get("RUSTFS_KMS_BACKEND") != "vault-transit"
        or storage.get("RUSTFS_KMS_ENABLE") != "true"
    ):
        raise ValueError("external_kms_required")
    if storage.get("RUSTFS_KMS_ALLOW_INSECURE_DEV_DEFAULTS") not in (None, "false"):
        raise ValueError("insecure_kms_forbidden")


def main() -> int:
    try:
        validate_package(json.loads((ROOT / "compose.json").read_text(encoding="utf-8")))
    except (ValueError, KeyError, TypeError, OSError):
        print(json.dumps({"package_valid": False, "code": "package_validation_failed"}))
        return 1
    print(
        json.dumps(
            {
                "package_valid": True,
                "host_docker_command_available": shutil.which("docker") is not None,
                "wsl_command_available": shutil.which("wsl.exe") is not None,
                "selected_backend": "Ubuntu-24.04/local Unix socket",
                "engine_availability_checked": False,
                "private_state_prepared": (ROOT / "state" / "identity.json").is_file(),
                "containers_started": False,
                "network_tested": False,
                "migrations_applied": False,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
