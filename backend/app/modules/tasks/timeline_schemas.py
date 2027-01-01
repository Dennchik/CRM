"""Контракты продукта задач используют общую форму переписки платформы."""

from uuid import UUID

from pydantic import BaseModel, Field

from app.platform_core.workspace.contracts import (
    DiscussionAttention as TaskAttention,
)
from app.platform_core.workspace.contracts import (
    DiscussionEntryResponse,
)
from app.platform_core.workspace.contracts import (
    DiscussionMention as TaskMention,
)
from app.platform_core.workspace.contracts import (
    DiscussionMessageCreate as TaskMessageCreate,
)
from app.platform_core.workspace.contracts import (
    DiscussionPreview as TaskTimelinePreview,
)
from app.platform_core.workspace.contracts import (
    DiscussionReadInput as TaskReadInput,
)

__all__ = [
    "DiscussionEntryResponse",
    "TaskAttention",
    "TaskMessageCreate",
    "TaskMention",
    "TaskReadInput",
    "TaskTimelinePreview",
    "TaskTimelineEntryResponse",
    "TaskTimelineResponse",
]


class TaskTimelineEntryResponse(DiscussionEntryResponse):
    task_id: UUID


class TaskTimelineResponse(BaseModel):
    items: list[TaskTimelineEntryResponse]
    has_more: bool
    can_send: bool
    attention: TaskAttention = Field(default_factory=TaskAttention)
