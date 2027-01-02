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
from app.platform_core.automations import designer
from app.platform_core.automations.designer_contracts import (
    DraftUpdate,
    PreviewRequest,
    PublishDraft,
    preview,
)

Session = Annotated[AsyncSession, Depends(get_tenant_db_session)]
Viewer = Annotated[TenantContext, Depends(require_core_permission("product.view"))]
Manager = Annotated[TenantContext, Depends(require_core_permission("product.manage"))]


def build_router(base_profile: interactions.InteractionProfile, suffix: str) -> APIRouter:
    router = APIRouter(
        prefix=f"/organizations/current/automations/{suffix}", tags=["Product Automations"]
    )

    async def selected_profile(
        rule_id: UUID, context: Viewer, session: Session
    ) -> interactions.InteractionProfile:
        selected = interactions.rule_profile(base_profile, rule_id)
        await interactions.get_state(session, context.tenant_id, selected)
        return selected

    def root_profile() -> interactions.InteractionProfile:
        return base_profile

    profile_dependency = Depends(selected_profile if "{rule_id}" in suffix else root_profile)

    @router.get("", response_model=interactions.InteractionInfo)
    async def get_setting(
        context: Viewer,
        session: Session,
        profile: interactions.InteractionProfile = profile_dependency,
    ) -> interactions.InteractionInfo:
        return await interactions.get_info(session, context.tenant_id, profile)

    @router.put("", response_model=interactions.InteractionInfo)
    async def update_setting(
        data: interactions.InteractionUpdate,
        context: Manager,
        session: Session,
        profile: interactions.InteractionProfile = profile_dependency,
    ) -> interactions.InteractionInfo:
        return await interactions.configure(session, context, data, profile)

    @router.put("/draft", response_model=interactions.InteractionInfo)
    async def save_draft(
        data: DraftUpdate,
        context: Manager,
        session: Session,
        profile: interactions.InteractionProfile = profile_dependency,
    ) -> interactions.InteractionInfo:
        return await designer.save_draft(session, context, data, profile)

    @router.post("/publish", response_model=interactions.InteractionInfo)
    async def publish_draft(
        data: PublishDraft,
        context: Manager,
        session: Session,
        profile: interactions.InteractionProfile = profile_dependency,
    ) -> interactions.InteractionInfo:
        return await designer.publish_draft(session, context, data, profile)

    @router.post("/preview")
    async def preview_draft(
        data: PreviewRequest,
        context: Viewer,
        profile: interactions.InteractionProfile = profile_dependency,
    ) -> dict[str, object]:
        if data.definition.trigger != profile.definition().trigger:
            raise HTTPException(422, detail="Схема относится к другому сценарию.")
        return preview(data)

    @router.get("/versions")
    async def versions(
        context: Viewer,
        session: Session,
        limit: Annotated[int, Query(ge=1, le=100)] = 10,
        offset: Annotated[int, Query(ge=0)] = 0,
        profile: interactions.InteractionProfile = profile_dependency,
    ) -> dict[str, object]:
        return await designer.history(session, context.tenant_id, limit, offset, profile)

    @router.get("/deliveries/{delivery_id}/trace")
    async def execution_trace(
        delivery_id: UUID,
        context: Viewer,
        session: Session,
        profile: interactions.InteractionProfile = profile_dependency,
    ) -> dict[str, object]:
        return await designer.trace(session, context.tenant_id, delivery_id, profile)

    @router.get("/status", response_model=monitoring.DeliveryStatus)
    async def status(
        context: Viewer,
        session: Session,
        profile: interactions.InteractionProfile = profile_dependency,
    ) -> monitoring.DeliveryStatus:
        return await monitoring.consumer_status(session, context.tenant_id, profile.consumer)

    @router.get("/deliveries", response_model=monitoring.DeliveryPage)
    async def deliveries(
        context: Viewer,
        session: Session,
        limit: Annotated[int, Query(ge=1, le=100)] = 10,
        offset: Annotated[int, Query(ge=0)] = 0,
        status: Literal["pending", "processing", "delivered", "dead"] | None = None,
        sort_field: Literal["occurred_at", "status", "attempts"] = "occurred_at",
        sort_direction: Literal["asc", "desc"] = "desc",
        profile: interactions.InteractionProfile = profile_dependency,
    ) -> monitoring.DeliveryPage:
        return await monitoring.consumer_deliveries(
            session,
            context.tenant_id,
            profile.consumer,
            limit=limit,
            offset=offset,
            status=status,
            sort_field=sort_field,
            sort_direction=sort_direction,
        )

    @router.get("/deliveries/{delivery_id}/attempts")
    async def attempts(
        delivery_id: UUID,
        context: Viewer,
        session: Session,
        profile: interactions.InteractionProfile = profile_dependency,
    ) -> list[dict[str, object]]:
        if (
            await monitoring.scoped_delivery(
                session, context.tenant_id, profile.consumer, delivery_id
            )
            is None
        ):
            raise HTTPException(
                404, detail={"code": "delivery_not_found", "message": "Доставка не найдена."}
            )
        return await monitoring.delivery_attempts(
            session, context.tenant_id, profile.consumer, delivery_id
        )

    class ReplayRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")
        reason: str = Field(min_length=1, max_length=1000)

    @router.post("/deliveries/{delivery_id}/replay")
    async def replay(
        delivery_id: UUID,
        data: ReplayRequest,
        context: Manager,
        session: Session,
        profile: interactions.InteractionProfile = profile_dependency,
    ) -> dict[str, bool]:
        info = await interactions.get_info(session, context.tenant_id, profile)
        if not info.enabled or not info.available:
            raise HTTPException(
                409,
                detail={
                    "code": "interaction_unavailable",
                    "message": "Сначала включите взаимодействие и необходимые продукты.",
                },
            )
        delivery = await monitoring.scoped_delivery(
            session, context.tenant_id, profile.consumer, delivery_id
        )
        if delivery is None:
            raise HTTPException(
                404, detail={"code": "delivery_not_found", "message": "Доставка не найдена."}
            )
        changed = await replay_dead_delivery(
            session, event_id=delivery.event_id, consumer_code=profile.consumer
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
                    "code": profile.code,
                },
            )
        await session.commit()
        return {"replayed": changed}

    if "{rule_id}" not in suffix:

        @router.get("/rules")
        async def list_rules(context: Viewer, session: Session) -> dict[str, object]:
            rules = await interactions.list_rule_states(session, context.tenant_id, base_profile)
            return {
                "items": [
                    {
                        "id": selected.rule_id,
                        "name": state.designer.draft.name,
                        "enabled": state.enabled,
                    }
                    for selected, state in rules
                ]
            }

        @router.post("/rules", status_code=201)
        async def create_rule(
            data: interactions.RuleCreate, context: Manager, session: Session
        ) -> dict[str, object]:
            return await interactions.create_rule(session, context, data, base_profile)

    return router


router = build_router(interactions.TASK_PROFILE, "task-completion-activity")
warehouse_router = build_router(interactions.WAREHOUSE_PROFILE, "warehouse-document-activity")

task_rules_router = build_router(
    interactions.TASK_PROFILE, "task-completion-activity/rules/{rule_id}"
)
warehouse_rules_router = build_router(
    interactions.WAREHOUSE_PROFILE, "warehouse-document-activity/rules/{rule_id}"
)
