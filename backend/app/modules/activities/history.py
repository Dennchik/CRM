"""Транзакционные операции сохранения истории при удалении CRM-целей."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.activities.models import Activity, Comment

TARGET_CONFIG = {
    "deal": ("deal_id", "deal_title_snapshot"),
    "company": ("company_id", "company_name_snapshot"),
    "contact": ("contact_id", "contact_name_snapshot"),
    "lead": ("lead_id", "lead_title_snapshot"),
}


async def detach_target_history(
    session: AsyncSession,
    tenant_id: UUID,
    target_type: str,
    target_id: UUID,
    target_name: str,
) -> tuple[int, int]:
    """Сохраняет snapshots и снимает ссылки; commit выполняет вызывающий сервис."""
    if target_type not in TARGET_CONFIG:
        raise ValueError(f"Unsupported history target: {target_type}")

    target_column, snapshot_column = TARGET_CONFIG[target_type]
    activity_fk = getattr(Activity, target_column)

    activities = list(
        await session.scalars(
            select(Activity)
            .where(
                Activity.tenant_id == tenant_id,
                activity_fk == target_id,
            )
            .with_for_update()
        )
    )
    for activity in activities:
        setattr(activity, snapshot_column, target_name)
        setattr(activity, target_column, None)

    comments = list(
        await session.scalars(
            select(Comment)
            .where(
                Comment.tenant_id == tenant_id,
                getattr(Comment, target_column) == target_id,
            )
            .with_for_update()
        )
    )
    for comment in comments:
        comment.target_type = target_type
        comment.target_name = target_name
        comment.deal_id = None
        comment.company_id = None
        comment.contact_id = None
        comment.lead_id = None

    await session.flush()
    return len(activities), len(comments)
