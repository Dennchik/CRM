from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_tenant_db_session, require_core_permission
from app.core.tenant import TenantContext
from app.modules.audit import service as audit
from app.modules.events import monitoring
from app.modules.events.service import replay_dead_delivery
from app.modules.product_registry import interactions

router = APIRouter(
    prefix="/organizations/current/automations/task-completion-activity",
    tags=["Product Automations"],
)
Session = Annotated[AsyncSession, Depends(get_tenant_db_session)]
Viewer = Annotated[TenantContext, Depends(require_core_permission("product.view"))]
Manager = Annotated[TenantContext, Depends(require_core_permission("product.manage"))]


@router.get("", response_model=interactions.InteractionInfo)
async def get_setting(context: Viewer, session: Session) -> interactions.InteractionInfo:
    return await interactions.get_info(session, context.tenant_id)


@router.put("", response_model=interactions.InteractionInfo)
async def update_setting(
    data: interactions.InteractionUpdate, context: Manager, session: Session
) -> interactions.InteractionInfo:
    return await interactions.configure(session, context, data)


@router.get("/status", response_model=monitoring.DeliveryStatus)
async def status(context: Viewer, session: Session) -> monitoring.DeliveryStatus:
    return await monitoring.consumer_status(session, context.tenant_id, interactions.CONSUMER_CODE)


@router.get("/deliveries", response_model=monitoring.DeliveryPage)
async def deliveries(
    context: Viewer,
    session: Session,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
    status: Literal["pending", "processing", "delivered", "dead"] | None = None,
    sort_field: Literal["occurred_at", "status", "attempts"] = "occurred_at",
    sort_direction: Literal["asc", "desc"] = "desc",
) -> monitoring.DeliveryPage:
    return await monitoring.consumer_deliveries(
        session,
        context.tenant_id,
        interactions.CONSUMER_CODE,
        limit=limit,
        offset=offset,
        status=status,
        sort_field=sort_field,
        sort_direction=sort_direction,
    )


@router.get("/deliveries/{delivery_id}/attempts")
async def attempts(delivery_id: UUID, context: Viewer, session: Session) -> list[dict[str, object]]:
    if (
        await monitoring.scoped_delivery(
            session, context.tenant_id, interactions.CONSUMER_CODE, delivery_id
        )
        is None
    ):
        raise HTTPException(
            404, detail={"code": "delivery_not_found", "message": "Доставка не найдена."}
        )
    return await monitoring.delivery_attempts(
        session, context.tenant_id, interactions.CONSUMER_CODE, delivery_id
    )


class ReplayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=1000)


@router.post("/deliveries/{delivery_id}/replay")
async def replay(
    delivery_id: UUID, data: ReplayRequest, context: Manager, session: Session
) -> dict[str, bool]:
    info = await interactions.get_info(session, context.tenant_id)
    if not info.enabled or not info.available:
        raise HTTPException(
            409,
            detail={
                "code": "interaction_unavailable",
                "message": "Сначала включите взаимодействие и необходимые продукты.",
            },
        )
    delivery = await monitoring.scoped_delivery(
        session, context.tenant_id, interactions.CONSUMER_CODE, delivery_id
    )
    if delivery is None:
        raise HTTPException(
            404, detail={"code": "delivery_not_found", "message": "Доставка не найдена."}
        )
    changed = await replay_dead_delivery(
        session, event_id=delivery.event_id, consumer_code=interactions.CONSUMER_CODE
    )
    if changed:
        await audit.record(
            session,
            "interaction.delivery_replayed",
            actor_id=context.user_id,
            tenant_id=context.tenant_id,
            details={
                "delivery_id": str(delivery_id),
                "reason": data.reason,
                "code": interactions.INTERACTION_CODE,
            },
        )
    await session.commit()
    return {"replayed": changed}
