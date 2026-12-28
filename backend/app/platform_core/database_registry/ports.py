"""Secret resolution contracts; implementations must never log secret material."""

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True, slots=True)
class DatabaseCredentials:
    username: str
    password: str = field(repr=False)


class SecretProvider(Protocol):
    async def resolve(self, secret_ref: str) -> DatabaseCredentials:
        """Resolve a secret reference into database credentials."""

    async def store(self, secret_ref: str, credentials: DatabaseCredentials) -> None:
        """Persist credentials in the managed secret store."""

    async def delete(self, secret_ref: str) -> None:
        """Delete a secret created by an incomplete provisioning saga."""
