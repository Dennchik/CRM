from typing import cast
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.entity_lifecycle import ensure_entity_active, set_entity_archive_state
from app.core.query import apply_list_options
from app.core.schemas import ListQuery
from app.core.tenant import TenantContext
from app.modules.activities.history import detach_target_history
from app.modules.audit import service as audit_service
from app.modules.companies import service as companies_service
from app.modules.companies.models import Company
from app.modules.contacts import service as contacts_service
from app.modules.contacts.models import Contact
from app.modules.deals.errors import (
    DealNotFoundError,
    ParticipantExistsError,
    ParticipantNotFoundError,
    PipelineHasDealsError,
    PipelineNotFoundError,
    StageHasDealsError,
    StageNotFoundError,
)
from app.modules.deals.models import Deal, DealParticipant, DealTransition, Pipeline, PipelineStage
from app.modules.deals.schemas import (
    DealCreate,
    DealUpdate,
    PipelineCreate,
    PipelineStageUpdate,
)
from app.modules.events.service import publish_event
from app.modules.leads import service as leads_service
from app.modules.leads.models import Lead
from app.modules.relationships.lifecycle import prepare_endpoint_deletion
from app.modules.relationships.schemas import EntityReference
from app.platform_core.identity import directory as identity_directory

DEFAULT_PIPELINE_NAME = "Воронка продаж"
DEFAULT_STAGES: tuple[tuple[str, str | None], ...] = (
    ("Новый", None),
    ("В работе", None),
    ("Предложение", None),
    ("Переговоры", None),
    ("Закрыта успешно", "won"),
    ("Закрыта без сделки", "lost"),
)

DealRow = tuple[Deal, str, UUID, str, str | None, str | None, str | None, str | None]
DealQueryRow = tuple[Deal, str, UUID, str, str | None, str | None, str | None]


def _status_for_outcome(outcome: str | None) -> str:
    return outcome if outcome in ("won", "lost") else "open"


async def _record_transition(
    session: AsyncSession,
    context: TenantContext,
    deal_id: UUID,
    from_stage_id: UUID | None,
    from_stage_name: str | None,
    to_stage: PipelineStage,
    to_status: str,
) -> None:
    session.add(
        DealTransition(
            tenant_id=context.tenant_id,
            deal_id=deal_id,
            from_stage_id=from_stage_id,
            to_stage_id=to_stage.id,
            from_stage_name=from_stage_name,
            to_stage_name=to_stage.name,
            to_status=to_status,
            actor_id=context.user_id,
            actor_name=context.user_name,
        )
    )


async def seed_default_pipeline(session: AsyncSession, tenant_id: UUID) -> None:
    """Воронка по умолчанию для новой организации (в транзакции регистрации)."""
    pipeline = Pipeline(tenant_id=tenant_id, name=DEFAULT_PIPELINE_NAME)
    session.add(pipeline)
    await session.flush()
    _add_stages(session, tenant_id, pipeline.id, DEFAULT_STAGES)


def _add_stages(
    session: AsyncSession,
    tenant_id: UUID,
    pipeline_id: UUID,
    stages: tuple[tuple[str, str | None], ...] | list[tuple[str, str | None]],
) -> list[PipelineStage]:
    result = []
    for position, (name, outcome) in enumerate(stages, start=1):
        stage = PipelineStage(
            tenant_id=tenant_id,
            pipeline_id=pipeline_id,
            name=name,
            position=position,
            outcome=outcome,
        )
        session.add(stage)
        result.append(stage)
    return result


async def create_pipeline(
    session: AsyncSession, context: TenantContext, data: PipelineCreate
) -> tuple[Pipeline, list[PipelineStage]]:
    pipeline = Pipeline(tenant_id=context.tenant_id, name=data.name)
    session.add(pipeline)
    await session.flush()
    stages_source: list[tuple[str, str | None]]
    if data.stages:
        stages_source = [(stage.name, stage.outcome) for stage in data.stages]
    else:
        stages_source = list(DEFAULT_STAGES)
    stages = _add_stages(session, context.tenant_id, pipeline.id, stages_source)
    await audit_service.record(
        session,
        "pipeline.created",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"name": pipeline.name, "stages": len(stages)},
    )
    await session.commit()
    return pipeline, stages


async def _get_pipeline(
    session: AsyncSession, tenant_id: UUID, pipeline_id: UUID
) -> tuple[Pipeline, list[PipelineStage]]:
    pipeline = await session.scalar(
        select(Pipeline).where(Pipeline.id == pipeline_id, Pipeline.tenant_id == tenant_id)
    )
    if pipeline is None:
        raise PipelineNotFoundError()
    stages = list(
        await session.scalars(
            select(PipelineStage)
            .where(PipelineStage.pipeline_id == pipeline.id)
            .order_by(PipelineStage.position, PipelineStage.id)
        )
    )
    return pipeline, stages


async def list_pipelines(
    session: AsyncSession, tenant_id: UUID, query: ListQuery, search: str | None = None
) -> tuple[list[Pipeline], dict[UUID, list[PipelineStage]], int]:
    conditions = [Pipeline.tenant_id == tenant_id]
    if search:
        conditions.append(Pipeline.name.ilike(f"%{search}%"))
    statement = apply_list_options(
        select(Pipeline).where(*conditions),
        Pipeline,
        query,
        allowed_sort={"name", "created_at", "updated_at"},
        default_sort="created_at",
    )
    pipelines = list(await session.scalars(statement))
    grouped: dict[UUID, list[PipelineStage]] = {pipeline.id: [] for pipeline in pipelines}
    if pipelines:
        stage_rows = await session.scalars(
            select(PipelineStage)
            .where(PipelineStage.pipeline_id.in_([p.id for p in pipelines]))
            .order_by(PipelineStage.pipeline_id, PipelineStage.position, PipelineStage.id)
        )
        for stage in stage_rows:
            grouped[stage.pipeline_id].append(stage)
    total = await session.scalar(select(func.count()).select_from(Pipeline).where(*conditions))
    return pipelines, grouped, total or 0


async def get_pipeline(
    session: AsyncSession, tenant_id: UUID, pipeline_id: UUID
) -> tuple[Pipeline, list[PipelineStage]]:
    return await _get_pipeline(session, tenant_id, pipeline_id)


async def update_pipeline(
    session: AsyncSession, context: TenantContext, pipeline_id: UUID, name: str
) -> tuple[Pipeline, list[PipelineStage]]:
    pipeline, stages = await _get_pipeline(session, context.tenant_id, pipeline_id)
    pipeline.name = name
    await audit_service.record(
        session,
        "pipeline.updated",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"pipeline_id": str(pipeline.id), "fields": ["name"]},
    )
    await session.commit()
    await session.refresh(pipeline)
    return pipeline, stages


async def delete_pipeline(session: AsyncSession, context: TenantContext, pipeline_id: UUID) -> None:
    pipeline, stages = await _get_pipeline(session, context.tenant_id, pipeline_id)
    stage_ids = [stage.id for stage in stages]
    if stage_ids:
        deals_count = await session.scalar(
            select(func.count()).select_from(Deal).where(Deal.stage_id.in_(stage_ids))
        )
        if deals_count:
            raise PipelineHasDealsError()
    await audit_service.record(
        session,
        "pipeline.deleted",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"pipeline_id": str(pipeline.id), "name": pipeline.name},
    )
    await session.delete(pipeline)
    await session.commit()


async def add_stage(
    session: AsyncSession,
    context: TenantContext,
    pipeline_id: UUID,
    name: str,
    outcome: str | None = None,
) -> PipelineStage:
    pipeline, stages = await _get_pipeline(session, context.tenant_id, pipeline_id)
    position = max((stage.position for stage in stages), default=0) + 1
    stage = PipelineStage(
        tenant_id=context.tenant_id,
        pipeline_id=pipeline.id,
        name=name,
        position=position,
        outcome=outcome,
    )
    session.add(stage)
    await audit_service.record(
        session,
        "stage.created",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"pipeline_id": str(pipeline.id), "name": name},
    )
    await session.commit()
    await session.refresh(stage)
    return stage


async def _get_stage(session: AsyncSession, tenant_id: UUID, stage_id: UUID) -> PipelineStage:
    stage = await session.scalar(
        select(PipelineStage).where(
            PipelineStage.id == stage_id, PipelineStage.tenant_id == tenant_id
        )
    )
    if stage is None:
        raise StageNotFoundError()
    return stage


async def update_stage(
    session: AsyncSession,
    context: TenantContext,
    pipeline_id: UUID,
    stage_id: UUID,
    data: PipelineStageUpdate,
) -> PipelineStage:
    stage = await _get_stage(session, context.tenant_id, stage_id)
    if stage.pipeline_id != pipeline_id:
        raise StageNotFoundError()
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(stage, field, value)
    await audit_service.record(
        session,
        "stage.updated",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"stage_id": str(stage.id), "fields": sorted(changes)},
    )
    await session.commit()
    await session.refresh(stage)
    return stage


async def delete_stage(
    session: AsyncSession, context: TenantContext, pipeline_id: UUID, stage_id: UUID
) -> None:
    stage = await _get_stage(session, context.tenant_id, stage_id)
    if stage.pipeline_id != pipeline_id:
        raise StageNotFoundError()
    deals_count = await session.scalar(
        select(func.count()).select_from(Deal).where(Deal.stage_id == stage.id)
    )
    if deals_count:
        raise StageHasDealsError()
    await audit_service.record(
        session,
        "stage.deleted",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"stage_id": str(stage.id), "name": stage.name},
    )
    await session.delete(stage)
    await session.commit()


async def _validate_links(
    session: AsyncSession,
    tenant_id: UUID,
    company_id: UUID | None,
    contact_id: UUID | None,
    lead_id: UUID | None,
) -> None:
    if company_id is not None:
        company = await companies_service.get_company(session, tenant_id, company_id)
        ensure_entity_active(company, "company")
    if contact_id is not None:
        contact = await contacts_service.get_contact(session, tenant_id, contact_id)
        ensure_entity_active(contact, "contact")
    if lead_id is not None:
        lead, _, _ = await leads_service.get_lead(session, tenant_id, lead_id)
        ensure_entity_active(lead, "lead")


def _row_statement(
    deal_id: UUID | None, tenant_id: UUID
) -> Select[*DealQueryRow]:
    statement = (
        select(
            Deal,
            PipelineStage.name,
            Pipeline.id,
            Pipeline.name,
            Company.name,
            Contact.full_name,
            Lead.title,
        )
        .join(PipelineStage, PipelineStage.id == Deal.stage_id)
        .join(Pipeline, Pipeline.id == PipelineStage.pipeline_id)
        .outerjoin(Company, Company.id == Deal.company_id)
        .outerjoin(Contact, Contact.id == Deal.contact_id)
        .outerjoin(Lead, Lead.id == Deal.lead_id)
        .where(Deal.tenant_id == tenant_id)
    )
    if deal_id is not None:
        statement = statement.where(Deal.id == deal_id)
    return cast(Select[*DealQueryRow], statement)


async def _validate_member(tenant_id: UUID, user_id: UUID) -> None:
    await identity_directory.ensure_active_member(tenant_id, user_id)


async def create_deal(session: AsyncSession, context: TenantContext, data: DealCreate) -> DealRow:
    stage = await _get_stage(session, context.tenant_id, data.stage_id)
    await _validate_links(
        session, context.tenant_id, data.company_id, data.contact_id, data.lead_id
    )
    if data.owner_id is not None:
        await _validate_member(context.tenant_id, data.owner_id)
    deal = Deal(
        tenant_id=context.tenant_id,
        status=_status_for_outcome(stage.outcome),
        **data.model_dump(),
    )
    session.add(deal)
    # deal.id присваивается на INSERT: без flush снимок перехода получил бы deal_id=NULL.
    await session.flush()
    await _record_transition(session, context, deal.id, None, None, stage, deal.status)
    await audit_service.record(
        session,
        "deal.created",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"title": deal.title, "stage_id": str(stage.id), "status": deal.status},
    )
    if deal.status == "won":
        await publish_event(
            session,
            tenant_id=context.tenant_id,
            event_type="crm.deal.won",
            producer="crm",
            payload={"deal_id": str(deal.id), "stage_id": str(stage.id)},
        )
    await session.commit()
    return await get_deal(session, context.tenant_id, deal.id)


async def get_deal(session: AsyncSession, tenant_id: UUID, deal_id: UUID) -> DealRow:
    row = (await session.execute(_row_statement(deal_id, tenant_id))).first()
    if row is None:
        raise DealNotFoundError()
    owner_name = (
        await identity_directory.get_user_name(tenant_id, row[0].owner_id)
        if row[0].owner_id is not None
        else None
    )
    return row[0], row[1], row[2], row[3], row[4], row[5], row[6], owner_name


async def list_deals(
    session: AsyncSession,
    tenant_id: UUID,
    query: ListQuery,
    search: str | None = None,
    status: str | None = None,
    pipeline_id: UUID | None = None,
    include_archived: bool = False,
) -> tuple[list[DealRow], int]:
    conditions = [Deal.tenant_id == tenant_id]
    if not include_archived:
        conditions.append(Deal.archived_at.is_(None))
    if search:
        conditions.append(Deal.title.ilike(f"%{search}%"))
    if status is not None:
        conditions.append(Deal.status == status)
    if pipeline_id is not None:
        stage_ids = select(PipelineStage.id).where(
            PipelineStage.tenant_id == tenant_id, PipelineStage.pipeline_id == pipeline_id
        )
        conditions.append(Deal.stage_id.in_(stage_ids))
    statement = apply_list_options(
        _row_statement(None, tenant_id).where(*conditions),
        Deal,
        query,
        allowed_sort={"title", "status", "amount", "created_at", "updated_at"},
        default_sort="created_at",
    )
    rows = (await session.execute(statement)).all()
    total = await session.scalar(select(func.count()).select_from(Deal).where(*conditions))
    owner_names = await identity_directory.get_user_names(
        tenant_id, (row[0].owner_id for row in rows if row[0].owner_id is not None)
    )
    return [
        (
            row[0],
            row[1],
            row[2],
            row[3],
            row[4],
            row[5],
            row[6],
            owner_names.get(row[0].owner_id) if row[0].owner_id is not None else None,
        )
        for row in rows
    ], total or 0


async def update_deal(
    session: AsyncSession, context: TenantContext, deal_id: UUID, data: DealUpdate
) -> DealRow:
    deal, old_stage_name, _, _, _, _, _, _ = await get_deal(session, context.tenant_id, deal_id)
    ensure_entity_active(deal, "deal")
    changes = data.model_dump(exclude_unset=True)
    old_stage_id = deal.stage_id
    old_status = deal.status
    moved_to_stage: PipelineStage | None = None
    if "stage_id" in changes:
        stage = await _get_stage(session, context.tenant_id, changes["stage_id"])
        # Смена этапа пересчитывает статус: won/lost-этап закрывает сделку.
        deal.status = _status_for_outcome(stage.outcome)
        if changes["stage_id"] != old_stage_id:
            moved_to_stage = stage
    await _validate_links(
        session,
        context.tenant_id,
        changes.get("company_id"),
        changes.get("contact_id"),
        changes.get("lead_id"),
    )
    if changes.get("owner_id") is not None:
        await _validate_member(context.tenant_id, changes["owner_id"])
    for field, value in changes.items():
        setattr(deal, field, value)
    if moved_to_stage is not None:
        await _record_transition(
            session,
            context,
            deal.id,
            old_stage_id,
            old_stage_name,
            moved_to_stage,
            deal.status,
        )
    await audit_service.record(
        session,
        "deal.updated",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"deal_id": str(deal.id), "fields": sorted(changes), "status": deal.status},
    )
    if old_status != "won" and deal.status == "won":
        await publish_event(
            session,
            tenant_id=context.tenant_id,
            event_type="crm.deal.won",
            producer="crm",
            payload={"deal_id": str(deal.id), "stage_id": str(deal.stage_id)},
        )
    await session.commit()
    # updated_at вычисляется БД: без refresh lazy-загрузка упала бы в async-сессии.
    await session.refresh(deal)
    return await get_deal(session, context.tenant_id, deal_id)


async def archive_deal(session: AsyncSession, context: TenantContext, deal_id: UUID) -> DealRow:
    await lock_deal_for_lifecycle(session, context.tenant_id, deal_id)
    deal, *_ = await get_deal(session, context.tenant_id, deal_id)
    await set_entity_archive_state(
        session, context, deal, entity_type="deal", display_name=deal.title, archived=True
    )
    await session.commit()
    return await get_deal(session, context.tenant_id, deal_id)


async def restore_deal(session: AsyncSession, context: TenantContext, deal_id: UUID) -> DealRow:
    await lock_deal_for_lifecycle(session, context.tenant_id, deal_id)
    deal, *_ = await get_deal(session, context.tenant_id, deal_id)
    await set_entity_archive_state(
        session, context, deal, entity_type="deal", display_name=deal.title, archived=False
    )
    await session.commit()
    return await get_deal(session, context.tenant_id, deal_id)


async def delete_deal(session: AsyncSession, context: TenantContext, deal_id: UUID) -> None:
    deal, _, _, _, _, _, _, _ = await get_deal(session, context.tenant_id, deal_id)
    await prepare_endpoint_deletion(
        session, context, EntityReference(product_code="crm", entity_type="deal", entity_id=deal.id)
    )
    await detach_target_history(session, context.tenant_id, "deal", deal.id, deal.title)
    await audit_service.record(
        session,
        "deal.deleted",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"deal_id": str(deal.id), "title": deal.title},
    )
    await session.delete(deal)
    await session.commit()


async def list_transitions(
    session: AsyncSession, tenant_id: UUID, deal_id: UUID, query: ListQuery
) -> tuple[list[DealTransition], int]:
    deal_exists = await session.scalar(
        select(Deal.id).where(Deal.id == deal_id, Deal.tenant_id == tenant_id)
    )
    if deal_exists is None:
        raise DealNotFoundError()
    conditions = [DealTransition.deal_id == deal_id, DealTransition.tenant_id == tenant_id]
    statement = apply_list_options(
        select(DealTransition).where(*conditions),
        DealTransition,
        query,
        allowed_sort={"created_at"},
        default_sort="created_at",
    )
    rows = list(await session.scalars(statement))
    total = await session.scalar(
        select(func.count()).select_from(DealTransition).where(*conditions)
    )
    return rows, total or 0


async def list_participants(
    session: AsyncSession, tenant_id: UUID, deal_id: UUID
) -> list[tuple[DealParticipant, str | None]]:
    deal_exists = await session.scalar(
        select(Deal.id).where(Deal.id == deal_id, Deal.tenant_id == tenant_id)
    )
    if deal_exists is None:
        raise DealNotFoundError()
    participants = list(
        await session.scalars(
            select(DealParticipant)
            .where(DealParticipant.deal_id == deal_id, DealParticipant.tenant_id == tenant_id)
            .order_by(DealParticipant.created_at, DealParticipant.id)
        )
    )
    user_names = await identity_directory.get_user_names(
        tenant_id, (participant.user_id for participant in participants)
    )
    return [(participant, user_names.get(participant.user_id)) for participant in participants]


async def add_participant(
    session: AsyncSession, context: TenantContext, deal_id: UUID, user_id: UUID, role: str
) -> tuple[DealParticipant, str | None]:
    deal, *_ = await get_deal(session, context.tenant_id, deal_id)
    ensure_entity_active(deal, "deal")
    await _validate_member(context.tenant_id, user_id)
    existing = await session.scalar(
        select(DealParticipant.id).where(
            DealParticipant.deal_id == deal_id,
            DealParticipant.user_id == user_id,
            DealParticipant.tenant_id == context.tenant_id,
        )
    )
    if existing is not None:
        raise ParticipantExistsError()
    participant = DealParticipant(
        tenant_id=context.tenant_id, deal_id=deal_id, user_id=user_id, role=role
    )
    session.add(participant)
    await audit_service.record(
        session,
        "deal.participant_added",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"deal_id": str(deal_id), "user_id": str(user_id), "role": role},
    )
    await session.commit()
    await session.refresh(participant)
    user_name = await identity_directory.get_user_name(context.tenant_id, user_id)
    return participant, user_name


async def remove_participant(
    session: AsyncSession, context: TenantContext, deal_id: UUID, participant_id: UUID
) -> None:
    deal, *_ = await get_deal(session, context.tenant_id, deal_id)
    ensure_entity_active(deal, "deal")
    participant = await session.scalar(
        select(DealParticipant).where(
            DealParticipant.id == participant_id,
            DealParticipant.deal_id == deal_id,
            DealParticipant.tenant_id == context.tenant_id,
        )
    )
    if participant is None:
        raise ParticipantNotFoundError()
    await audit_service.record(
        session,
        "deal.participant_removed",
        actor_id=context.user_id,
        tenant_id=context.tenant_id,
        details={"deal_id": str(deal_id), "participant_id": str(participant.id)},
    )
    await session.delete(participant)
    await session.commit()


async def list_relationship_records_for_company(
    session: AsyncSession, tenant_id: UUID, company_id: UUID
) -> list[Deal]:
    """Публичная выборка сделок, связанных с указанной компанией."""
    return list(
        await session.scalars(
            select(Deal)
            .where(Deal.tenant_id == tenant_id, Deal.company_id == company_id)
            .order_by(Deal.created_at.desc(), Deal.id)
        )
    )


async def list_relationship_records_for_contact(
    session: AsyncSession, tenant_id: UUID, contact_id: UUID
) -> list[Deal]:
    """Публичная выборка сделок, связанных с указанным контактом."""
    return list(
        await session.scalars(
            select(Deal)
            .where(Deal.tenant_id == tenant_id, Deal.contact_id == contact_id)
            .order_by(Deal.created_at.desc(), Deal.id)
        )
    )


async def list_relationship_records_for_lead(
    session: AsyncSession, tenant_id: UUID, lead_id: UUID
) -> list[Deal]:
    """Публичная выборка сделок, связанных с указанным лидом."""
    return list(
        await session.scalars(
            select(Deal)
            .where(Deal.tenant_id == tenant_id, Deal.lead_id == lead_id)
            .order_by(Deal.created_at.desc(), Deal.id)
        )
    )


async def lock_deal_for_lifecycle(session: AsyncSession, tenant_id: UUID, deal_id: UUID) -> None:
    deal = await session.scalar(
        select(Deal).where(Deal.id == deal_id, Deal.tenant_id == tenant_id).with_for_update()
    )
    if deal is None:
        raise DealNotFoundError()
