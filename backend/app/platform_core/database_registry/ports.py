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
