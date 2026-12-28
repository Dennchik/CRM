from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EventEnvelope(BaseModel):
    """Версионированный публичный конверт платформенного события."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: UUID
    event_type: str = Field(min_length=3, max_length=160)
    schema_version: int = Field(ge=1)
    tenant_id: UUID
    occurred_at: datetime
    producer: str = Field(min_length=1, max_length=64)
    correlation_id: UUID | None = None
    causation_id: UUID | None = None
    payload: dict[str, Any]
