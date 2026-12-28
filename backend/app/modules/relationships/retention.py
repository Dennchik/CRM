"""Bounded retention purge for relationship lifecycle history and detached rows."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.relationships.models import ProductRelationship, RelationshipLifecycleEvent


@dataclass(frozen=True, slots=True)
class RelationshipPurgeResult:
    """Counts for one bounded maintenance batch."""

    events_deleted: int
    relationships_deleted: int
    cutoff: datetime


async def purge_expired_relationship_data(
    session: AsyncSession,
    *,
    retention_days: int,
    batch_size: int = 500,
    now: datetime | None = None,
) -> RelationshipPurgeResult:
    """Delete expired history and detached generic rows in the caller's transaction.

    Active PRESERVE_TOMBSTONE rows are never purged: their deleted endpoint snapshot
    remains part of the live relationship until the owning product restores the endpoint.
    Rows and events are locked with SKIP LOCKED so multiple maintenance workers can
    safely process independent batches. The caller owns commit/rollback.
    """
    if retention_days < 1:
        raise ValueError("retention_days must be greater than zero")
    if not 1 <= batch_size <= 5000:
        raise ValueError("batch_size must be between 1 and 5000")

    reference_time = now or datetime.now(UTC)
    if reference_time.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    cutoff = reference_time - timedelta(days=retention_days)

    unresolved_tombstone = exists(
        select(ProductRelationship.id).where(
            ProductRelationship.id == RelationshipLifecycleEvent.relationship_id,
            ProductRelationship.tenant_id == RelationshipLifecycleEvent.tenant_id,
            ProductRelationship.deleted_at.is_(None),
            or_(
                ProductRelationship.source_deleted_at.is_not(None),
                ProductRelationship.target_deleted_at.is_not(None),
            ),
        )
    )
    event_ids = list(
        await session.scalars(
            select(RelationshipLifecycleEvent.id)
            .where(
                RelationshipLifecycleEvent.occurred_at < cutoff,
                ~unresolved_tombstone,
            )
            .order_by(RelationshipLifecycleEvent.occurred_at, RelationshipLifecycleEvent.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    )
    events_deleted = 0
    if event_ids:
        await session.execute(
            delete(RelationshipLifecycleEvent).where(RelationshipLifecycleEvent.id.in_(event_ids))
        )
        events_deleted = len(event_ids)

    recent_history = exists(
        select(RelationshipLifecycleEvent.id).where(
            RelationshipLifecycleEvent.relationship_id == ProductRelationship.id,
            RelationshipLifecycleEvent.tenant_id == ProductRelationship.tenant_id,
            RelationshipLifecycleEvent.occurred_at >= cutoff,
        )
    )
    relationship_ids = list(
        await session.scalars(
            select(ProductRelationship.id)
            .where(
                ProductRelationship.deleted_at.is_not(None),
                ProductRelationship.deleted_at < cutoff,
                ~recent_history,
            )
            .order_by(ProductRelationship.deleted_at, ProductRelationship.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    )
    relationships_deleted = 0
    if relationship_ids:
        await session.execute(
            delete(ProductRelationship).where(ProductRelationship.id.in_(relationship_ids))
        )
        relationships_deleted = len(relationship_ids)

    return RelationshipPurgeResult(
        events_deleted=events_deleted,
        relationships_deleted=relationships_deleted,
        cutoff=cutoff,
    )


async def purge_configured_relationship_data(
    session: AsyncSession,
    *,
    now: datetime | None = None,
) -> RelationshipPurgeResult:
    """Run one purge batch using the platform retention settings."""
    from app.core.config import get_settings

    settings = get_settings()
    return await purge_expired_relationship_data(
        session,
        retention_days=settings.relationship_history_retention_days,
        batch_size=settings.relationship_retention_batch_size,
        now=now,
    )
