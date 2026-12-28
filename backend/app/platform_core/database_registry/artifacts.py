"""Encrypted object-storage adapter for durable tenant database backup artifacts."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError


class BackupArtifactError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class BackupArtifact:
    object_key: str
    sha256: str
    size_bytes: int
    tenant_id: str
    placement_id: str
    database_instance_id: str


class S3BackupArtifactStore:
    """S3-compatible store; encryption at rest is enforced with an explicit KMS key."""

    def __init__(
        self,
        *,
        bucket: str,
        kms_key_id: str,
        prefix: str = "crystal/tenant-database-backups",
        region_name: str | None = None,
        endpoint_url: str | None = None,
        retention_days: int = 30,
    ) -> None:
        if not bucket or not kms_key_id:
            raise ValueError("Backup bucket and KMS key are required.")
        self._bucket = bucket
        self._kms_key_id = kms_key_id
        self._prefix = prefix.strip("/")
        self._region_name = region_name
        self._endpoint_url = endpoint_url
        if not 1 <= retention_days <= 3650:
            raise ValueError("Backup retention must be between 1 and 3650 days.")
        self._retention_days = retention_days

    def _client(self) -> Any:
        return boto3.client(
            "s3",
            region_name=self._region_name,
            endpoint_url=self._endpoint_url,
            config=Config(
                retries={"max_attempts": 5, "mode": "standard"},
                connect_timeout=5,
                read_timeout=60,
                s3={"addressing_style": "path"} if self._endpoint_url else {},
            ),
        )

    def object_key(self, tenant_id: str, operation_id: str) -> str:
        return f"{self._prefix}/{tenant_id}/{operation_id}.dump"

    async def put_file(self, path: Path, artifact: BackupArtifact) -> None:
        def upload() -> None:
            client = self._client()
            try:
                client.upload_file(
                    str(path),
                    self._bucket,
                    artifact.object_key,
                    ExtraArgs={
                        "ServerSideEncryption": "aws:kms",
                        "SSEKMSKeyId": self._kms_key_id,
                        "ObjectLockMode": "GOVERNANCE",
                        "ObjectLockRetainUntilDate": datetime.now(UTC)
                        + timedelta(days=self._retention_days),
                        "Metadata": {
                            "sha256": artifact.sha256,
                            "tenant-id": artifact.tenant_id,
                            "placement-id": artifact.placement_id,
                            "database-instance-id": artifact.database_instance_id,
                            "size-bytes": str(artifact.size_bytes),
                        },
                    },
                )
            except (BotoCoreError, ClientError, OSError):
                raise BackupArtifactError("Backup artifact could not be uploaded.") from None

        await asyncio.to_thread(upload)

    async def head(self, object_key: str) -> dict[str, str] | None:
        def inspect() -> dict[str, str] | None:
            try:
                response = self._client().head_object(Bucket=self._bucket, Key=object_key)
                metadata = response.get("Metadata", {})
                return {
                    "sha256": str(metadata.get("sha256", "")),
                    "tenant_id": str(metadata.get("tenant-id", "")),
                    "placement_id": str(metadata.get("placement-id", "")),
                    "database_instance_id": str(metadata.get("database-instance-id", "")),
                    "size_bytes": str(metadata.get("size-bytes", response.get("ContentLength", 0))),
                    "kms_key_id": str(response.get("SSEKMSKeyId", "")),
                    "object_lock_mode": str(response.get("ObjectLockMode", "")),
                    "retention_until": str(response.get("ObjectLockRetainUntilDate", "")),
                    "legal_hold_status": str(response.get("ObjectLockLegalHoldStatus", "OFF")),
                }
            except ClientError as exc:
                if exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") == 404:
                    return None
                raise BackupArtifactError("Backup artifact metadata is unavailable.") from None
            except BotoCoreError:
                raise BackupArtifactError("Backup artifact storage is unavailable.") from None

        return await asyncio.to_thread(inspect)

    async def download(self, object_key: str, destination: Path) -> None:
        def fetch() -> None:
            try:
                self._client().download_file(self._bucket, object_key, str(destination))
            except (BotoCoreError, ClientError, OSError):
                raise BackupArtifactError("Backup artifact could not be downloaded.") from None

        await asyncio.to_thread(fetch)
