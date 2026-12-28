"""Secret providers for local development and managed production secret stores."""

from __future__ import annotations

import asyncio
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr

from app.platform_core.database_registry.ports import DatabaseCredentials

_SECRET_REF_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,254}$")
_SECRET_SEGMENT_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _credentials_from_payload(payload: object) -> DatabaseCredentials:
    if not isinstance(payload, dict):
        raise RuntimeError("Secret payload must be an object.")
    username = payload.get("username")
    password = payload.get("password")
    if not isinstance(username, str) or not username.strip():
        raise RuntimeError("Secret payload does not contain a valid username.")
    if not isinstance(password, str) or not password:
        raise RuntimeError("Secret payload does not contain a valid password.")
    return DatabaseCredentials(username=username, password=password)


class EnvironmentSecretProvider:
    """Environment-backed provider restricted to local/test environments."""

    def __init__(self, *, environment: str) -> None:
        self._environment = environment

    async def store(self, secret_ref: str, credentials: DatabaseCredentials) -> None:
        raise RuntimeError(
            "EnvironmentSecretProvider cannot persist generated production credentials."
        )

    async def delete(self, secret_ref: str) -> None:
        return None

    async def resolve(self, secret_ref: str) -> DatabaseCredentials:
        if self._environment not in {"local", "test"}:
            raise RuntimeError(
                "EnvironmentSecretProvider is permitted only in local/test environments."
            )
        if not re.fullmatch(r"^[A-Z][A-Z0-9_]{2,127}$", secret_ref):
            raise ValueError("Invalid environment secret reference.")

        raw_secret = os.environ.get(secret_ref)
        if not raw_secret:
            raise RuntimeError("Secret referenced by the registry was not found.")
        try:
            payload = json.loads(raw_secret)
        except json.JSONDecodeError:
            raise RuntimeError("Environment secret must be JSON.") from None
        return _credentials_from_payload(payload)


class FileSecretProvider:
    """Общее файловое хранилище credentials только для локального запуска и тестов."""

    def __init__(self, *, root: Path, environment: str) -> None:
        if environment not in {"local", "test"}:
            raise RuntimeError("Файловые секреты разрешены только в local/test.")
        self._root = root.resolve()

    def _path(self, secret_ref: str) -> Path:
        if not _SECRET_REF_PATTERN.fullmatch(secret_ref):
            raise ValueError("Некорректная ссылка на локальный секрет.")
        segments = secret_ref.split("/")
        if any(segment in {"", ".", ".."} for segment in segments):
            raise ValueError("Некорректная ссылка на локальный секрет.")
        candidate = self._root.joinpath(*segments)
        path = candidate.with_name(candidate.name + ".json").resolve()
        if not path.is_relative_to(self._root):
            raise ValueError("Ссылка выходит за границы хранилища секретов.")
        return path

    def _store(self, path: Path, credentials: DatabaseCredentials) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".secret-")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as target:
                json.dump(
                    {"username": credentials.username, "password": credentials.password}, target
                )
            os.chmod(temporary, 0o600)
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)

    async def store(self, secret_ref: str, credentials: DatabaseCredentials) -> None:
        await asyncio.to_thread(self._store, self._path(secret_ref), credentials)

    async def resolve(self, secret_ref: str) -> DatabaseCredentials:
        path = self._path(secret_ref)
        try:
            payload = await asyncio.to_thread(path.read_text, encoding="utf-8")
            return _credentials_from_payload(json.loads(payload))
        except (OSError, ValueError):
            raise RuntimeError("Локальные credentials отсутствуют или повреждены.") from None

    async def delete(self, secret_ref: str) -> None:
        await asyncio.to_thread(self._path(secret_ref).unlink, missing_ok=True)


class VaultSecretProvider:
    """HashiCorp Vault KV v2 adapter implementing the existing SecretProvider contract.

    secret_ref is a path relative to the configured KV mount, for example
    crystal/tenants/<tenant-id>/runtime.
    """

    def __init__(
        self,
        *,
        address: str,
        token: SecretStr | None = None,
        token_file: str | None = None,
        kv_mount: str = "secret",
        namespace: str | None = None,
        ca_bundle: str | None = None,
        timeout_seconds: float = 5.0,
    ) -> None:
        parsed = urlsplit(address)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
            raise ValueError("Vault address must be an HTTPS URL without embedded credentials.")
        if parsed.query or parsed.fragment:
            raise ValueError("Vault address must not contain a query or fragment.")
        if not _SECRET_SEGMENT_PATTERN.fullmatch(kv_mount):
            raise ValueError("Invalid Vault KV mount name.")
        if token is None and not token_file:
            raise ValueError("Vault token or Vault Agent token file is required.")

        self._address = address.rstrip("/")
        self._token = token
        self._token_file = Path(token_file).expanduser() if token_file else None
        self._kv_mount = kv_mount
        self._namespace = namespace
        self._ca_bundle = ca_bundle
        self._timeout_seconds = timeout_seconds

    def _read_token(self) -> str:
        if self._token_file is not None:
            try:
                token = self._token_file.read_text(encoding="utf-8").strip()
            except OSError:
                raise RuntimeError("Vault Agent token file is unavailable.") from None
        else:
            token = self._token.get_secret_value() if self._token else ""
        if not token or any(char.isspace() for char in token):
            raise RuntimeError("Vault authentication token is missing or invalid.")
        return token

    def _validate_reference(self, secret_ref: str) -> None:
        if not _SECRET_REF_PATTERN.fullmatch(secret_ref):
            raise ValueError("Invalid Vault secret reference.")
        segments = secret_ref.split("/")
        if any(
            segment in {"", ".", ".."} or not _SECRET_SEGMENT_PATTERN.fullmatch(segment)
            for segment in segments
        ):
            raise ValueError("Invalid Vault secret reference.")

    async def store(self, secret_ref: str, credentials: DatabaseCredentials) -> None:
        self._validate_reference(secret_ref)
        headers = {"X-Vault-Token": self._read_token()}
        if self._namespace:
            headers["X-Vault-Namespace"] = self._namespace
        url = f"{self._address}/v1/{self._kv_mount}/data/{secret_ref}"
        try:
            async with httpx.AsyncClient(
                verify=self._ca_bundle or True,
                timeout=httpx.Timeout(self._timeout_seconds),
                follow_redirects=False,
            ) as client:
                response = await client.put(
                    url,
                    headers=headers,
                    json={
                        "data": {"username": credentials.username, "password": credentials.password}
                    },
                )
                response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in {401, 403}:
                raise RuntimeError("Vault rejected the configured application identity.") from None
            raise RuntimeError("Vault could not persist the requested secret.") from None
        except httpx.HTTPError:
            raise RuntimeError("Vault is unavailable while persisting a secret.") from None

    async def delete(self, secret_ref: str) -> None:
        self._validate_reference(secret_ref)
        headers = {"X-Vault-Token": self._read_token()}
        if self._namespace:
            headers["X-Vault-Namespace"] = self._namespace
        url = f"{self._address}/v1/{self._kv_mount}/metadata/{secret_ref}"
        try:
            async with httpx.AsyncClient(
                verify=self._ca_bundle or True,
                timeout=httpx.Timeout(self._timeout_seconds),
                follow_redirects=False,
            ) as client:
                response = await client.delete(url, headers=headers)
                if response.status_code != 404:
                    response.raise_for_status()
        except httpx.HTTPStatusError:
            raise RuntimeError(
                "Vault could not remove an incomplete provisioning secret."
            ) from None
        except httpx.HTTPError:
            raise RuntimeError("Vault is unavailable while removing a secret.") from None

    async def resolve(self, secret_ref: str) -> DatabaseCredentials:
        self._validate_reference(secret_ref)
        headers = {"X-Vault-Token": self._read_token()}
        if self._namespace:
            headers["X-Vault-Namespace"] = self._namespace
        url = f"{self._address}/v1/{self._kv_mount}/data/{secret_ref}"
        try:
            async with httpx.AsyncClient(
                verify=self._ca_bundle or True,
                timeout=httpx.Timeout(self._timeout_seconds),
                follow_redirects=False,
            ) as client:
                response = await client.get(url, headers=headers)
                response.raise_for_status()
                envelope = response.json()
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            if status_code == 404:
                raise RuntimeError(
                    "Vault secret referenced by the registry was not found."
                ) from None
            if status_code in {401, 403}:
                raise RuntimeError("Vault rejected the configured application identity.") from None
            raise RuntimeError("Vault could not resolve the requested secret.") from None
        except (httpx.HTTPError, ValueError):
            raise RuntimeError("Vault is unavailable or returned an invalid response.") from None

        try:
            secret_data = envelope["data"]["data"]
        except (KeyError, TypeError):
            raise RuntimeError("Vault KV v2 response has an invalid structure.") from None
        return _credentials_from_payload(secret_data)
