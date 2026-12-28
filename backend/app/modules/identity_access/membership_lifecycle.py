from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit import service as audit_service
from app.modules.deals.models import Deal, DealParticipant
from app.modules.identity_access.errors import MemberNotFoundError
from app.modules.identity_access.models import (
    Membership,
    MembershipDeactivationAssignment,
    MembershipDeactivationNotice,
    User,
)
from app.modules.tasks.models import Task, TaskParticipant


async def deactivate_membership(
    session: AsyncSession, tenant_id: UUID, actor_id: UUID, user_id: UUID
) -> MembershipDeactivationNotice | None:
    membership = await session.scalar(
        select(Membership)
        .where(Membership.tenant_id == tenant_id, Membership.user_id == user_id)
        .with_for_update()
    )
    if membership is None or membership.role_code == "owner":
        raise MemberNotFoundError()

    existing_notice = await session.scalar(
        select(MembershipDeactivationNotice).where(
            MembershipDeactivationNotice.tenant_id == tenant_id,
            MembershipDeactivationNotice.membership_user_id == user_id,
        )
    )
    if not membership.is_active:
        return existing_notice

    membership.is_active = False
    user = await session.get(User, user_id)
    member_name = user.full_name if user else "Неизвестный пользователь"
    assignment_rows: list[tuple[str, UUID, str | None, str]] = []

    deals = await session.execute(
        select(Deal.id, Deal.title).where(Deal.tenant_id == tenant_id, Deal.owner_id == user_id)
    )
    assignment_rows.extend(("deal_owner", row.id, None, row.title) for row in deals)

    deal_participants = await session.execute(
        select(DealParticipant.deal_id, DealParticipant.role, Deal.title)
        .join(
            Deal,
            (Deal.id == DealParticipant.deal_id) & (Deal.tenant_id == DealParticipant.tenant_id),
        )
        .where(DealParticipant.tenant_id == tenant_id, DealParticipant.user_id == user_id)
    )
    assignment_rows.extend(
        ("deal_participant", row.deal_id, row.role, row.title) for row in deal_participants
    )

    tasks = await session.execute(
        select(Task.id, Task.title).where(Task.tenant_id == tenant_id, Task.owner_id == user_id)
    )
    assignment_rows.extend(("task_owner", row.id, None, row.title) for row in tasks)

    task_participants = await session.execute(
        select(TaskParticipant.task_id, TaskParticipant.role, Task.title)
        .join(
            Task,
            (Task.id == TaskParticipant.task_id) & (Task.tenant_id == TaskParticipant.tenant_id),
        )
        .where(TaskParticipant.tenant_id == tenant_id, TaskParticipant.user_id == user_id)
    )
    assignment_rows.extend(
        ("task_participant", row.task_id, row.role, row.title) for row in task_participants
    )

    notice = None
    if assignment_rows:
        notice = MembershipDeactivationNotice(
            tenant_id=tenant_id,
            membership_user_id=user_id,
            member_name=member_name,
            status="open",
        )
        session.add(notice)
        await session.flush()
        for assignment_type, entity_id, role, title in assignment_rows:
            session.add(
                MembershipDeactivationAssignment(
                    tenant_id=tenant_id,
                    notice_id=notice.id,
                    assignment_type=assignment_type,
                    entity_id=entity_id,
                    assigned_user_id=user_id,
                    role=role,
                    entity_title=title,
                )
            )

    await audit_service.record(
        session,
        "membership.deactivated",
        actor_id=actor_id,
        tenant_id=tenant_id,
        details={
            "user_id": str(user_id),
            "member_name": member_name,
            "preserved_assignments": len(assignment_rows),
            "notice_id": str(notice.id) if notice else None,
        },
    )
    await session.commit()
    return notice


async def list_deactivation_notices(
    session: AsyncSession, tenant_id: UUID
) -> list[tuple[MembershipDeactivationNotice, list[MembershipDeactivationAssignment]]]:
    notices = list(
        await session.scalars(
            select(MembershipDeactivationNotice)
            .where(MembershipDeactivationNotice.tenant_id == tenant_id)
            .order_by(MembershipDeactivationNotice.created_at.desc())
        )
    )
    result = []
    for notice in notices:
        assignments = list(
            await session.scalars(
                select(MembershipDeactivationAssignment)
                .where(
                    MembershipDeactivationAssignment.tenant_id == tenant_id,
                    MembershipDeactivationAssignment.notice_id == notice.id,
                )
                .order_by(MembershipDeactivationAssignment.entity_title)
            )
        )
        result.append((notice, assignments))
    return result


async def process_deactivation_assignment(
    session: AsyncSession,
    tenant_id: UUID,
    actor_id: UUID,
    notice_id: UUID,
    assignment_id: UUID,
    new_assignee_id: UUID | None,
    *,
    core_session: AsyncSession | None = None,
) -> MembershipDeactivationNotice:
    notice = await session.scalar(
        select(MembershipDeactivationNotice)
        .where(
            MembershipDeactivationNotice.id == notice_id,
            MembershipDeactivationNotice.tenant_id == tenant_id,
        )
        .with_for_update()
    )
    if notice is None:
        raise MemberNotFoundError()
    assignment = await session.scalar(
        select(MembershipDeactivationAssignment)
        .where(
            MembershipDeactivationAssignment.id == assignment_id,
            MembershipDeactivationAssignment.notice_id == notice_id,
            MembershipDeactivationAssignment.tenant_id == tenant_id,
        )
        .with_for_update()
    )
    if assignment is None:
        raise MemberNotFoundError()
    if assignment.is_processed:
        return notice

    if new_assignee_id is not None:
        from app.modules.identity_access.service import ensure_active_member

        await ensure_active_member(core_session or session, tenant_id, new_assignee_id)

    if assignment.assignment_type == "deal_owner":
        entity = await session.scalar(
            select(Deal).where(Deal.id == assignment.entity_id, Deal.tenant_id == tenant_id)
        )
        if entity is not None and entity.owner_id == assignment.assigned_user_id:
            entity.owner_id = new_assignee_id
    elif assignment.assignment_type == "deal_participant":
        entity = await session.scalar(
            select(DealParticipant).where(
                DealParticipant.deal_id == assignment.entity_id,
                DealParticipant.tenant_id == tenant_id,
                DealParticipant.user_id == assignment.assigned_user_id,
                DealParticipant.role == assignment.role,
            )
        )
        if entity is not None:
            if new_assignee_id is None:
                await session.delete(entity)
            else:
                entity.user_id = new_assignee_id
    elif assignment.assignment_type == "task_owner":
        entity = await session.scalar(
            select(Task).where(Task.id == assignment.entity_id, Task.tenant_id == tenant_id)
        )
        if entity is not None and entity.owner_id == assignment.assigned_user_id:
            entity.owner_id = new_assignee_id
    elif assignment.assignment_type == "task_participant":
        entity = await session.scalar(
            select(TaskParticipant).where(
                TaskParticipant.task_id == assignment.entity_id,
                TaskParticipant.tenant_id == tenant_id,
                TaskParticipant.user_id == assignment.assigned_user_id,
                TaskParticipant.role == assignment.role,
            )
        )
        if entity is not None:
            if new_assignee_id is None:
                await session.delete(entity)
            else:
                entity.user_id = new_assignee_id
    else:
        raise ValueError("Неизвестный тип назначения.")

    assignment.is_processed = True
    assignment.new_assignee_id = new_assignee_id
    assignment.processed_at = datetime.now(UTC)
    pending = await session.scalar(
        select(MembershipDeactivationAssignment.id)
        .where(
            MembershipDeactivationAssignment.notice_id == notice.id,
            MembershipDeactivationAssignment.tenant_id == tenant_id,
            MembershipDeactivationAssignment.is_processed.is_(False),
            MembershipDeactivationAssignment.id != assignment.id,
        )
        .limit(1)
    )
    if pending is None:
        notice.status = "resolved"
        notice.resolved_at = datetime.now(UTC)

    await audit_service.record(
        session,
        "membership.assignment_processed",
        actor_id=actor_id,
        tenant_id=tenant_id,
        details={
            "notice_id": str(notice.id),
            "assignment_id": str(assignment.id),
            "assignment_type": assignment.assignment_type,
            "new_assignee_id": str(new_assignee_id) if new_assignee_id else None,
        },
    )
    await session.commit()
    return notice


async def create_deactivation_notice(
    session: AsyncSession,
    tenant_id: UUID,
    actor_id: UUID,
    user_id: UUID,
    member_name: str,
) -> MembershipDeactivationNotice:
    """Tenant-side idempotent half of the Core Membership deactivation saga."""
    existing_notice = await session.scalar(
        select(MembershipDeactivationNotice)
        .where(
            MembershipDeactivationNotice.tenant_id == tenant_id,
            MembershipDeactivationNotice.membership_user_id == user_id,
        )
        .with_for_update()
    )
    if existing_notice is not None:
        return existing_notice

    assignment_rows: list[tuple[str, UUID, str | None, str]] = []
    deals = await session.execute(
        select(Deal.id, Deal.title).where(Deal.tenant_id == tenant_id, Deal.owner_id == user_id)
    )
    assignment_rows.extend(("deal_owner", row.id, None, row.title) for row in deals)

    deal_participants = await session.execute(
        select(DealParticipant.deal_id, DealParticipant.role, Deal.title)
        .join(
            Deal,
            (Deal.id == DealParticipant.deal_id) & (Deal.tenant_id == DealParticipant.tenant_id),
        )
        .where(DealParticipant.tenant_id == tenant_id, DealParticipant.user_id == user_id)
    )
    assignment_rows.extend(
        ("deal_participant", row.deal_id, row.role, row.title) for row in deal_participants
    )

    tasks = await session.execute(
        select(Task.id, Task.title).where(Task.tenant_id == tenant_id, Task.owner_id == user_id)
    )
    assignment_rows.extend(("task_owner", row.id, None, row.title) for row in tasks)

    task_participants = await session.execute(
        select(TaskParticipant.task_id, TaskParticipant.role, Task.title)
        .join(
            Task,
            (Task.id == TaskParticipant.task_id) & (Task.tenant_id == TaskParticipant.tenant_id),
        )
        .where(TaskParticipant.tenant_id == tenant_id, TaskParticipant.user_id == user_id)
    )
    assignment_rows.extend(
        ("task_participant", row.task_id, row.role, row.title) for row in task_participants
    )

    now = datetime.now(UTC)
    notice = MembershipDeactivationNotice(
        tenant_id=tenant_id,
        membership_user_id=user_id,
        member_name=member_name,
        status="open" if assignment_rows else "resolved",
        resolved_at=None if assignment_rows else now,
    )
    session.add(notice)
    await session.flush()
    for assignment_type, entity_id, role, title in assignment_rows:
        session.add(
            MembershipDeactivationAssignment(
                tenant_id=tenant_id,
                notice_id=notice.id,
                assignment_type=assignment_type,
                entity_id=entity_id,
                assigned_user_id=user_id,
                role=role,
                entity_title=title,
            )
        )
    await audit_service.record(
        session,
        "membership.deactivated",
        actor_id=actor_id,
        tenant_id=tenant_id,
        details={
            "user_id": str(user_id),
            "member_name": member_name,
            "preserved_assignments": len(assignment_rows),
            "notice_id": str(notice.id),
            "cross_database_workflow": True,
        },
    )
    await session.flush()
    return notice
