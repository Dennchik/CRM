"""Общие правила явных упоминаний в обсуждениях задач и проектов."""

from uuid import UUID

from fastapi import HTTPException

from app.core.tenant import TenantContext
from app.platform_core.identity import directory as identity_directory


async def prepare_mentions(context: TenantContext, ids: list[UUID]) -> list[dict[str, str]]:
    if context.user_id in ids:
        raise HTTPException(422, detail="Выберите другого сотрудника для упоминания.")
    await identity_directory.ensure_active_members(context.tenant_id, ids)
    names = await identity_directory.get_user_names(context.tenant_id, ids)
    return [{"user_id": str(user_id), "name": names[user_id]} for user_id in ids]
