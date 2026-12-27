from dataclasses import dataclass
from typing import Literal

LifecyclePolicy = Literal["restrict", "preserve_tombstone", "detach"]


@dataclass(frozen=True, slots=True)
class RelationshipDefinition:
    relation_code: str
    definition_version: int
    owner_product: str
    source_product: str
    source_type: str
    target_product: str
    target_type: str
    source_label: str
    target_label: str
    storage: str
    source_max: int | None
    target_max: int | None
    allow_duplicates: bool = False
    allow_self_reference: bool = False
    metadata_fields: frozenset[str] = frozenset()
    source_delete_policy: LifecyclePolicy = "detach"
    target_delete_policy: LifecyclePolicy = "detach"


DEFINITIONS: dict[str, RelationshipDefinition] = {
    "tasks.task_deal_context": RelationshipDefinition(
        relation_code="tasks.task_deal_context",
        definition_version=1,
        owner_product="tasks",
        source_product="crm",
        source_type="deal",
        target_product="tasks",
        target_type="task",
        source_label="Задачи сделки",
        target_label="Основная сделка",
        storage="typed",
        source_max=None,
        target_max=1,
    ),
    "crm.deal_company": RelationshipDefinition(
        relation_code="crm.deal_company",
        definition_version=1,
        owner_product="crm",
        source_product="crm",
        source_type="deal",
        target_product="crm",
        target_type="company",
        source_label="Сделки компании",
        target_label="Компания сделки",
        storage="typed",
        source_max=1,
        target_max=None,
    ),
    "crm.deal_contact": RelationshipDefinition(
        relation_code="crm.deal_contact",
        definition_version=1,
        owner_product="crm",
        source_product="crm",
        source_type="deal",
        target_product="crm",
        target_type="contact",
        source_label="Сделки контакта",
        target_label="Контакт сделки",
        storage="typed",
        source_max=1,
        target_max=None,
    ),
    "crm.deal_lead": RelationshipDefinition(
        relation_code="crm.deal_lead",
        definition_version=1,
        owner_product="crm",
        source_product="crm",
        source_type="deal",
        target_product="crm",
        target_type="lead",
        source_label="Сделки лида",
        target_label="Лид сделки",
        storage="typed",
        source_max=1,
        target_max=None,
    ),
    "tasks.task_company": RelationshipDefinition(
        relation_code="tasks.task_company",
        definition_version=1,
        owner_product="tasks",
        source_product="tasks",
        source_type="task",
        target_product="crm",
        target_type="company",
        source_label="Задачи компании",
        target_label="Компания задачи",
        storage="typed",
        source_max=1,
        target_max=None,
    ),
    "tasks.task_contact": RelationshipDefinition(
        relation_code="tasks.task_contact",
        definition_version=1,
        owner_product="tasks",
        source_product="tasks",
        source_type="task",
        target_product="crm",
        target_type="contact",
        source_label="Задачи контакта",
        target_label="Контакт задачи",
        storage="typed",
        source_max=1,
        target_max=None,
    ),
    "tasks.task_lead": RelationshipDefinition(
        relation_code="tasks.task_lead",
        definition_version=1,
        owner_product="tasks",
        source_product="tasks",
        source_type="task",
        target_product="crm",
        target_type="lead",
        source_label="Задачи лида",
        target_label="Лид задачи",
        storage="typed",
        source_max=1,
        target_max=None,
    ),
    "crm.contact_company": RelationshipDefinition(
        relation_code="crm.contact_company",
        definition_version=1,
        owner_product="crm",
        source_product="crm",
        source_type="contact",
        target_product="crm",
        target_type="company",
        source_label="Компании контакта",
        target_label="Контакты компании",
        storage="typed",
        source_max=None,
        target_max=None,
        metadata_fields=frozenset({"role"}),
    ),
    "crm.lead_company": RelationshipDefinition(
        relation_code="crm.lead_company",
        definition_version=1,
        owner_product="crm",
        source_product="crm",
        source_type="lead",
        target_product="crm",
        target_type="company",
        source_label="Лиды компании",
        target_label="Компания лида",
        storage="typed",
        source_max=1,
        target_max=None,
    ),
    "crm.lead_contact": RelationshipDefinition(
        relation_code="crm.lead_contact",
        definition_version=1,
        owner_product="crm",
        source_product="crm",
        source_type="lead",
        target_product="crm",
        target_type="contact",
        source_label="Лиды контакта",
        target_label="Контакт лида",
        storage="typed",
        source_max=1,
        target_max=None,
    ),
    "tasks.task_related_to_deal": RelationshipDefinition(
        relation_code="tasks.task_related_to_deal",
        definition_version=1,
        owner_product="tasks",
        source_product="tasks",
        source_type="task",
        target_product="crm",
        target_type="deal",
        source_label="Связанные сделки",
        target_label="Связанные задачи",
        storage="generic",
        source_max=None,
        target_max=None,
        source_delete_policy="preserve_tombstone",
        target_delete_policy="preserve_tombstone",
    ),
}


def get_definition(relation_code: str) -> RelationshipDefinition | None:
    return DEFINITIONS.get(relation_code)


def list_definitions() -> list[RelationshipDefinition]:
    return list(DEFINITIONS.values())
