"""Явное начальное заполнение только локальных служб пакета crystal-p4.

Без --apply выполняется только план. Базы и схемы этим скриптом не изменяются.
Содержимое ответов с токенами и ошибок поставщиков не выводится.
"""

import argparse
import json
import os
import ssl
from pathlib import Path
from typing import Any

import boto3
import httpx
from botocore.auth import S3SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.config import Config
from botocore.credentials import Credentials

from deploy.tdm.local.inspect_package import DATABASE, PROJECT, ROOT, validate_package

BUCKET = "crystal-tdm-isolated-backups"
KEY = "p4-backups"
STATE = ROOT / "state"


class SetupError(RuntimeError):
    pass


def private_path(relative: str) -> Path:
    path = (STATE / relative).resolve()
    if not path.is_relative_to(STATE.resolve()):
        raise SetupError("private_path_outside_state")
    return path


def read_private(relative: str) -> str:
    return private_path(relative).read_text(encoding="utf-8-sig").strip()


def write_new(relative: str, value: str) -> None:
    path = private_path(relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as target:
        target.write(value)


def require_identity() -> None:
    validate_package(json.loads((ROOT / "compose.json").read_text(encoding="utf-8")))
    identity = json.loads(read_private("identity.json"))
    if identity.get("project") != PROJECT or identity.get("core_database") != DATABASE:
        raise SetupError("isolated_identity_mismatch")


def vault_setup() -> None:
    context = ssl.create_default_context(cafile=str(STATE / "ca.crt"))
    with httpx.Client(
        base_url="https://127.0.0.1:18200/v1", verify=context, timeout=10, trust_env=False
    ) as client:

        def call(method: str, path: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
            response = client.request(method, path, json=data)
            if response.is_error:
                raise SetupError("vault_request_failed")
            return response.json() if response.content else {}

        initialized = call("GET", "/sys/init")["initialized"]
        material = private_path("vault-init.json")
        if not initialized:
            if material.exists():
                raise SetupError("vault_state_conflict")
            values = call("PUT", "/sys/init", {"secret_shares": 1, "secret_threshold": 1})
            write_new("vault-init.json", json.dumps(values))
        elif not material.is_file():
            raise SetupError("vault_already_initialized_outside_package")
        values = json.loads(read_private("vault-init.json"))
        sealed = call("GET", "/sys/seal-status")["sealed"]
        if sealed:
            unsealed = call("PUT", "/sys/unseal", {"key": values["keys_base64"][0]})
            if unsealed.get("sealed"):
                raise SetupError("vault_unseal_failed")
        client.headers["X-Vault-Token"] = values["root_token"]
        mounts = call("GET", "/sys/mounts")["data"]
        for name, kind in (("secret", "kv"), ("p4-kms-meta", "kv"), ("p4-transit", "transit")):
            if name + "/" not in mounts:
                payload: dict[str, Any] = {"type": kind}
                if kind == "kv":
                    payload["options"] = {"version": "2"}
                call("POST", f"/sys/mounts/{name}", payload)
            elif mounts[name + "/"]["type"] != kind or (
                kind == "kv" and mounts[name + "/"].get("options", {}).get("version") != "2"
            ):
                raise SetupError("vault_mount_conflict")
        for role in ("api", "worker", "storage"):
            policy = (ROOT / f"{role}-policy.hcl").read_text(encoding="utf-8")
            call("PUT", f"/sys/policies/acl/p4-{role}", {"policy": policy})
            token_file = private_path(f"identity/{role}/vault.token")
            if not token_file.exists():
                token = call(
                    "POST",
                    "/auth/token/create-orphan",
                    {
                        "policies": [f"p4-{role}"],
                        "no_default_policy": True,
                        "ttl": "24h",
                        "renewable": True,
                    },
                )["auth"]["client_token"]
                write_new(f"identity/{role}/vault.token", token)
        call(
            "PUT",
            "/secret/data/crystal/tdm-isolated/clusters/default/provisioning",
            {
                "data": {"username": "postgres", "password": read_private("secrets/tenant-root")},
            },
        )


def s3_client(*, worker: bool) -> Any:
    role = "worker" if worker else "root"
    return boto3.client(
        "s3",
        endpoint_url="https://127.0.0.1:19000",
        region_name="us-east-1",
        aws_access_key_id=read_private(f"secrets/storage-{role}-access"),
        aws_secret_access_key=read_private(f"secrets/storage-{role}-secret"),
        verify=str(STATE / "ca.crt"),
        config=Config(
            connect_timeout=5,
            read_timeout=10,
            retries={"max_attempts": 1},
            s3={"addressing_style": "path"},
            proxies={},
        ),
    )


def storage_setup() -> None:
    # Подпись запроса выполняет установленная библиотека поставщика, а не собственный код.
    context = ssl.create_default_context(cafile=str(STATE / "ca.crt"))
    credentials = Credentials(
        read_private("secrets/storage-root-access"), read_private("secrets/storage-root-secret")
    )
    base = "https://127.0.0.1:19000/rustfs/admin/v3"
    with httpx.Client(verify=context, timeout=10, trust_env=False) as client:

        def signed(method: str, path: str, body: bytes = b"") -> httpx.Response:
            request = AWSRequest(
                method=method,
                url=base + path,
                data=body,
                headers={"Content-Type": "application/json"},
            )
            S3SigV4Auth(credentials, "s3", "us-east-1").add_auth(request)
            return client.request(method, request.url, content=body, headers=dict(request.headers))

        response = signed("GET", f"/kms/keys/{KEY}")
        if response.status_code == 404:
            response = signed("POST", "/kms/keys", json.dumps({"tags": {"name": KEY}}).encode())
        if response.is_error:
            raise SetupError("storage_kms_setup_failed")
    client_s3 = s3_client(worker=False)
    names = {bucket["Name"] for bucket in client_s3.list_buckets()["Buckets"]}
    if BUCKET not in names:
        client_s3.create_bucket(Bucket=BUCKET, ObjectLockEnabledForBucket=True)
    lock = client_s3.get_object_lock_configuration(Bucket=BUCKET)["ObjectLockConfiguration"]
    if lock.get("ObjectLockEnabled") != "Enabled":
        raise SetupError("object_lock_not_enabled")
    client_s3.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})
    client_s3.put_bucket_encryption(
        Bucket=BUCKET,
        ServerSideEncryptionConfiguration={
            "Rules": [
                {
                    "ApplyServerSideEncryptionByDefault": {
                        "SSEAlgorithm": "aws:kms",
                        "KMSMasterKeyID": KEY,
                    },
                    "BucketKeyEnabled": False,
                }
            ]
        },
    )


def check_storage() -> None:
    # Только чтение именно выделенной учётной записью исполнителя.
    client = s3_client(worker=True)
    if client.get_bucket_versioning(Bucket=BUCKET).get("Status") != "Enabled":
        raise SetupError("bucket_versioning_not_enabled")
    lock = client.get_object_lock_configuration(Bucket=BUCKET)["ObjectLockConfiguration"]
    if lock.get("ObjectLockEnabled") != "Enabled":
        raise SetupError("object_lock_not_enabled")
    rules = client.get_bucket_encryption(Bucket=BUCKET)["ServerSideEncryptionConfiguration"][
        "Rules"
    ]
    if not any(
        rule["ApplyServerSideEncryptionByDefault"].get("SSEAlgorithm") == "aws:kms"
        and rule["ApplyServerSideEncryptionByDefault"].get("KMSMasterKeyID") == KEY
        for rule in rules
    ):
        raise SetupError("bucket_encryption_mismatch")
    client.list_objects_v2(Bucket=BUCKET, Prefix="acceptance/", MaxKeys=1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("vault", "storage", "check-storage"))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-project")
    args = parser.parse_args()
    if not args.apply:
        print(
            json.dumps({"mode": "plan", "project": PROJECT, "stage": args.stage, "changes": False})
        )
        return 0
    if args.confirm_project != PROJECT:
        print(json.dumps({"status": "blocked", "code": "explicit_project_confirmation_required"}))
        return 1
    try:
        require_identity()
        {"vault": vault_setup, "storage": storage_setup, "check-storage": check_storage}[
            args.stage
        ]()
        print(json.dumps({"status": "completed", "stage": args.stage, "migrations": False}))
        return 0
    except Exception as error:
        code = str(error) if isinstance(error, SetupError) else "local_setup_failed"
        print(json.dumps({"status": "blocked", "code": code}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
