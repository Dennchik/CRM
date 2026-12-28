from collections.abc import Iterator, MutableMapping

from app.modules.product_registry.contracts import RelationshipDefinition as RelationshipDefinition
from app.modules.product_registry.registry import list_relationship_definitions


class _ManifestDefinitions(MutableMapping[str, RelationshipDefinition]):
    """Lazy mutable test overlay over definitions owned by trusted product manifests."""

    def __init__(self) -> None:
        self._overrides: dict[str, RelationshipDefinition] = {}

    def _base(self) -> dict[str, RelationshipDefinition]:
        return {
            definition.relation_code: definition for definition in list_relationship_definitions()
        }

    def __getitem__(self, key: str) -> RelationshipDefinition:
        if key in self._overrides:
            return self._overrides[key]
        return self._base()[key]

    def __setitem__(self, key: str, value: RelationshipDefinition) -> None:
        self._overrides[key] = value

    def __delitem__(self, key: str) -> None:
        del self._overrides[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._base() | self._overrides)

    def __len__(self) -> int:
        return len(self._base() | self._overrides)


DEFINITIONS: MutableMapping[str, RelationshipDefinition] = _ManifestDefinitions()


def get_definition(relation_code: str) -> RelationshipDefinition | None:
    return DEFINITIONS.get(relation_code)


def list_definitions() -> list[RelationshipDefinition]:
    return list(DEFINITIONS.values())
