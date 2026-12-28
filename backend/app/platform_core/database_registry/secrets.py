"""Local/test secret provider. Production must use a managed Secret Manager adapter."""

import json
import os
import re

from app.platform_core.database_registry.ports import DatabaseCredentials

_SECRET_REF_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{2,127}$")


class EnvironmentSecretProvider:
    def __init__(self, *, environment: str) -> None:
        self._environment = environment

    async def resolve(self, secret_ref: str) -> DatabaseCredentials:
        if self._environment not in {"local", "test"}:
            raise RuntimeError(
                "EnvironmentSecretProvider разрешён только в local/test; "
                "для остальных сред подключите managed SecretProvider."
            )
        if not _SECRET_REF_PATTERN.fullmatch(secret_ref):
            raise ValueError("Некорректный secret_ref для EnvironmentSecretProvider.")

        raw_secret = os.environ.get(secret_ref)
        if not raw_secret:
            raise RuntimeError("Не найден секрет для указанного secret_ref.")

        try:
            payload = json.loads(raw_secret)
        except json.JSONDecodeError:
            raise RuntimeError("Секрет должен содержать JSON с username и password.") from None

        username = payload.get("username") if isinstance(payload, dict) else None
        password = payload.get("password") if isinstance(payload, dict) else None
        if not isinstance(username, str) or not username:
            raise RuntimeError("В секрете отсутствует корректный username.")
        if not isinstance(password, str) or not password:
            raise RuntimeError("В секрете отсутствует корректный password.")
        return DatabaseCredentials(username=username, password=password)
