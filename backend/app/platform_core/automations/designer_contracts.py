"""Проверенный конструктор первого утверждённого процесса."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LinkKind = Literal["company", "contact", "deal", "lead"]


def all_targets() -> list[LinkKind]:
    return ["company", "contact", "deal", "lead"]


class TitleCondition(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["title_contains"]
    value: str = Field(min_length=1, max_length=100)


class LinkCondition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["has_link"]
    value: LinkKind


class ConditionGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["group"]
    operator: Literal["and", "or"]
    items: list[
        Annotated[ConditionGroup | TitleCondition | LinkCondition, Field(discriminator="kind")]
    ] = Field(min_length=1, max_length=12)


def bounded_conditions(value: object) -> object:
    """Отклоняет слишком глубокий документ до рекурсивного разбора схемы."""
    stack = [(value, 1)]
    nodes = leaves = 0
    while stack:
        node, depth = stack.pop()
        nodes += 1
        if nodes > 24:
            raise ValueError("В схеме допускается не более 24 элементов.")
        is_group = isinstance(node, ConditionGroup) or (
            isinstance(node, dict) and node.get("kind") == "group"
        )
        if is_group:
            if depth > 3:
                raise ValueError("Допускается не более трёх уровней групп.")
            items = (
                node.items
                if isinstance(node, ConditionGroup)
                else node.get("items")
                if isinstance(node, dict)
                else None
            )
            if isinstance(items, list):
                if len(items) > 12:
                    raise ValueError("В группе допускается не более 12 элементов.")
                stack.extend((item, depth + 1) for item in items)
        else:
            leaves += 1
            if leaves > 12:
                raise ValueError("Допускается не более 12 условий.")
    return value


class ProcessDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    schema_version: Literal[1, 2] = 1
    name: str = Field(default="Активность при завершении задачи", min_length=1, max_length=80)
    trigger: Literal["tasks.task.completed", "warehouse.document.changed"] = "tasks.task.completed"
    title_contains: str = Field(default="", max_length=100)
    required_link: Literal["any", "company", "contact", "deal", "lead"] = "any"
    conditions: ConditionGroup | None = None
    action: Literal[
        "crm.record_task_completion_activity", "crm.record_warehouse_document_activity"
    ] = "crm.record_task_completion_activity"
    targets: list[LinkKind] = Field(default_factory=all_targets, min_length=1, max_length=4)

    @field_validator("schema_version", mode="before")
    @classmethod
    def exact_schema_version(cls, value: object) -> Literal[1, 2]:
        if type(value) is not int or value not in (1, 2):
            raise ValueError("Не поддерживается версия схемы процесса.")
        return 1 if value == 1 else 2

    @field_validator("conditions", mode="before")
    @classmethod
    def condition_limits(cls, value: object) -> object:
        return bounded_conditions(value)

    @model_validator(mode="after")
    def unambiguous_conditions(self) -> ProcessDefinition:
        warehouse = self.trigger == "warehouse.document.changed"
        if warehouse != (self.action == "crm.record_warehouse_document_activity"):
            raise ValueError("Событие и действие относятся к разным сценариям.")
        if warehouse:
            kinds = set(self.targets)
            if self.required_link != "any":
                kinds.add(self.required_link)
            stack = [self.conditions] if self.conditions else []
            while stack:
                group = stack.pop()
                for item in group.items:
                    if isinstance(item, ConditionGroup):
                        stack.append(item)
                    elif isinstance(item, LinkCondition):
                        kinds.add(item.value)
            if not kinds <= {"company", "deal"}:
                raise ValueError("Складской сценарий поддерживает только компании и сделки.")
        if self.schema_version == 1 and self.conditions is not None:
            raise ValueError("Группы условий требуют версии схемы 2.")
        if self.schema_version == 2 and (self.title_contains or self.required_link != "any"):
            raise ValueError("Используйте группы вместо прежних отдельных условий.")
        return self

    @field_validator("targets")
    @classmethod
    def unique_targets(cls, value: list[LinkKind]) -> list[LinkKind]:
        if len(set(value)) != len(value):
            raise ValueError("Вид связанного объекта указан повторно.")
        return value


class DesignerState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft_version: Annotated[int, Field(strict=True, ge=0)] = 0
    draft: ProcessDefinition = Field(default_factory=ProcessDefinition)
    published: ProcessDefinition | None = None
    published_revision: UUID | None = None


class DraftUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_draft_version: Annotated[int, Field(strict=True, ge=0)]
    definition: ProcessDefinition


class PublishDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_draft_version: Annotated[int, Field(strict=True, ge=0)]
    expected_configuration_version: UUID | None


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition: ProcessDefinition
    title: str = Field(min_length=1, max_length=200)
    links: list[LinkKind] = Field(default_factory=list, max_length=4)


class ConditionResult(BaseModel):
    kind: Literal["group", "title_contains", "has_link"]
    matched: bool
    operator: Literal["and", "or"] | None = None
    value: str | None = None
    items: list[ConditionResult] = Field(default_factory=list)


def explain_group(group: ConditionGroup, title: str, links: set[str]) -> ConditionResult:
    items = []
    for node in group.items:
        if isinstance(node, ConditionGroup):
            items.append(explain_group(node, title, links))
        elif isinstance(node, TitleCondition):
            items.append(
                ConditionResult(
                    kind=node.kind,
                    value=node.value,
                    matched=node.value.casefold() in title.casefold(),
                )
            )
        else:
            items.append(
                ConditionResult(kind=node.kind, value=node.value, matched=node.value in links)
            )
    matched = (
        all(item.matched for item in items)
        if group.operator == "and"
        else any(item.matched for item in items)
    )
    return ConditionResult(kind="group", operator=group.operator, matched=matched, items=items)


def explain(definition: ProcessDefinition, title: str, links: set[str]) -> ConditionResult:
    if definition.schema_version == 2:
        group = definition.conditions
    else:
        items: list[ConditionGroup | TitleCondition | LinkCondition] = []
        if definition.title_contains:
            items.append(TitleCondition(kind="title_contains", value=definition.title_contains))
        if definition.required_link != "any":
            items.append(LinkCondition(kind="has_link", value=definition.required_link))
        group = ConditionGroup(kind="group", operator="and", items=items) if items else None
    return (
        explain_group(group, title, links)
        if group
        else ConditionResult(kind="group", operator="and", matched=True)
    )


def matches(definition: ProcessDefinition, title: str, links: set[str]) -> bool:
    return explain(definition, title, links).matched


def group_matches(group: ConditionGroup, title: str, links: set[str]) -> bool:
    return explain_group(group, title, links).matched


def preview(data: PreviewRequest) -> dict[str, object]:
    explanation = explain(data.definition, data.title, set(data.links))
    matched = explanation.matched
    targets = (
        [target for target in data.definition.targets if target in data.links] if matched else []
    )
    return {
        "conditions_match": matched,
        "explanation": explanation.model_dump(mode="json"),
        "target_types": targets,
        "would_create_activity": bool(targets),
    }
