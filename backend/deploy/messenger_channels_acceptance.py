"""Приёмка закрытых каналов только в P1.4 с прежней проверочной записью."""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select, text

from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_engine, get_core_session_factory
from app.core.security import create_access_token
from app.core.tenant import TenantContext
from app.modules.messenger import service, timeline
from app.modules.messenger.models import Chat
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from app.platform_core.identity.models import Membership, Organization, User
from app.platform_core.workspace.contracts import DiscussionMessageCreate

QA_TENANT = UUID("f43d31eb-9ff4-4afa-84bc-d797bdfba551")


async def run(plan_path: Path, output: Path, approved: bool) -> None:
    if not approved:
        raise ValueError("Требуется отдельное разрешение пользователя и --approved.")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    temporary_id = UUID(plan["reuse_qa_user_id"])
    if UUID(plan["qa_tenant_id"]) != QA_TENANT:
        raise ValueError("Разрешена только приёмочная организация.")
    url = get_core_engine().url
    if url.host not in {"localhost", "127.0.0.1"} or url.port != 5434:
        raise ValueError("Разрешён только локальный сервер.")
    result: dict[str, Any] = {
        "started_at": datetime.now(UTC).isoformat(),
        "tenant_id": str(QA_TENANT),
        "temporary_user_id": str(temporary_id),
        "new_accounts_created": 0,
        "checks": [],
        "passed": False,
    }

    def save() -> None:
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def check(label: str, condition: bool) -> None:
        result["checks"].append({"name": label, "passed": bool(condition)})
        save()
        if not condition:
            raise AssertionError(label)

    async with get_core_session_factory()() as core:
        org = await core.get(Organization, QA_TENANT)
        if org is None or org.slug != "wms-p14-5645c742eb":
            raise ValueError("Организация не соответствует разрешению.")
        actors = (
            await core.execute(
                select(User, Membership.role_code)
                .join(Membership, Membership.user_id == User.id)
                .where(
                    Membership.tenant_id == QA_TENANT,
                    Membership.is_active.is_(True),
                    User.is_active.is_(True),
                )
            )
        ).all()
        owner = next(user for user, role in actors if role == "owner")
        admin = next(user for user, role in actors if role == "admin")
        owner_id, admin_id, owner_name = owner.id, admin.id, owner.full_name
        user = await core.get(User, temporary_id)
        members = list(
            await core.scalars(select(Membership).where(Membership.user_id == temporary_id))
        )
        if (
            user is None
            or not user.email.startswith("p51-chat-")
            or len(members) != 1
            or members[0].tenant_id != QA_TENANT
            or user.is_active
            or members[0].is_active
        ):
            raise ValueError(
                "Ожидается ранее созданная отключённая запись только с членством P1.4."
            )
        user.is_active = True
        members[0].is_active = True
        await core.commit()
    prefix = f"Приёмка каналов {uuid4().hex[:10]}"
    ids: list[str] = []
    resolver = create_tenant_database_resolver(get_settings())
    try:
        factory = await resolver.get_background_session_factory(QA_TENANT)
        headers = {
            actor: {
                "Authorization": f"Bearer {create_access_token(uid)}",
                "X-Tenant-ID": str(QA_TENANT),
            }
            for actor, uid in (("owner", owner_id), ("member", temporary_id), ("admin", admin_id))
        }
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8001/api/v1", timeout=30) as client:

            async def request(
                actor: str, method: str, path: str, data: Any = None, expected: int = 200
            ) -> Any:
                response = await client.request(method, path, headers=headers[actor], json=data)
                if response.status_code != expected:
                    raise AssertionError(
                        f"{method} {path}: {response.status_code}, ожидалось {expected}"
                    )
                return response.json() if response.content else None

            async def current(chat_id: str) -> Any:
                return await request("owner", "GET", f"/messenger/chats/{chat_id}")

            async def role(chat_id: str, uid: UUID, value: str) -> None:
                row = await current(chat_id)
                await request(
                    "owner",
                    "PUT",
                    f"/messenger/channels/{chat_id}/members/role",
                    {"user_id": str(uid), "role": value, "version": row["version"]},
                    204,
                )

            catalog = await request("owner", "GET", "/organizations/current/product-access")
            check(
                "Каналы объявлены доступной возможностью продукта",
                any(
                    row["product_code"] == "messenger"
                    and row["available"]
                    and "messenger.channels" in row["capabilities"]
                    for row in catalog
                ),
            )
            created = await request(
                "owner", "POST", "/messenger/channels", {"name": prefix, "member_ids": []}, 201
            )
            cid = created["id"]
            ids.append(cid)
            check(
                "Канал создаётся только с владельцем",
                created["kind"] == "channel"
                and created["member_count"] == 1
                and created["can_manage"]
                and created["can_send"],
            )
            for path in (
                f"/messenger/chats/{cid}",
                f"/messenger/chats/{cid}/members",
                f"/messenger/chats/{cid}/timeline",
            ):
                await request("admin", "GET", path, expected=404)
            check("Посторонний администратор не читает закрытый канал", True)
            for path in ("/messenger/channels", "/workspace/discussions"):
                data = await request("admin", "GET", path + "?search=" + prefix.replace(" ", "%20"))
                check(
                    "Посторонний не видит канал и его счётчик: " + path,
                    data["total"] == 0 and not data["items"],
                )
            await request(
                "owner",
                "POST",
                f"/messenger/chats/{cid}/members",
                {"user_id": str(temporary_id)},
                204,
            )
            subscriber = await request("member", "GET", f"/messenger/chats/{cid}")
            check(
                "Приглашённый участник получает только чтение",
                not subscriber["can_send"] and not subscriber["can_manage"],
            )
            denied = {"client_message_id": str(uuid4()), "body": "Недопустимая публикация"}
            await request("member", "POST", f"/messenger/chats/{cid}/messages", denied, 403)
            await request(
                "member",
                "PATCH",
                f"/messenger/chats/{cid}",
                {"name": "Не владелец", "version": subscriber["version"]},
                403,
            )
            await request(
                "member", "POST", f"/messenger/chats/{cid}/members", {"user_id": str(admin_id)}, 403
            )
            await request(
                "member",
                "PUT",
                f"/messenger/channels/{cid}/members/role",
                {"user_id": str(temporary_id), "role": "editor", "version": subscriber["version"]},
                403,
            )
            check("Подписчик не публикует и не повышает свои права", True)
            published = await request(
                "owner",
                "POST",
                f"/messenger/chats/{cid}/messages",
                {
                    "client_message_id": str(uuid4()),
                    "body": prefix + " публикация владельца",
                    "mention_ids": [str(temporary_id)],
                },
                201,
            )
            history = await request("member", "GET", f"/messenger/chats/{cid}/timeline")
            check(
                "Подписчик читает прежнюю историю и явное упоминание",
                not history["can_send"]
                and history["attention"]["mention_count"] == 1
                and any(row["id"] == published["id"] for row in history["items"]),
            )
            attention = await request(
                "member", "PUT", f"/messenger/chats/{cid}/read", {"position": published["position"]}
            )
            check(
                "Подписчик сохраняет личное прочтение",
                attention["unread_count"] == 0 and attention["mention_count"] == 0,
            )
            previous_version = (await current(cid))["version"]
            await role(cid, temporary_id, "editor")
            editor = await request("member", "GET", f"/messenger/chats/{cid}")
            check(
                "Редактор публикует без права управления составом",
                editor["can_send"] and not editor["can_manage"],
            )
            editor_message = {
                "client_message_id": str(uuid4()),
                "body": prefix + " публикация редактора",
            }
            repeated = await asyncio.gather(
                request("member", "POST", f"/messenger/chats/{cid}/messages", editor_message, 201),
                request("member", "POST", f"/messenger/chats/{cid}/messages", editor_message, 201),
            )
            check(
                "Повторная конкурентная публикация редактора создаёт одну запись",
                repeated[0]["id"] == repeated[1]["id"],
            )
            await request(
                "member", "POST", f"/messenger/chats/{cid}/members", {"user_id": str(admin_id)}, 403
            )
            await request(
                "member",
                "PUT",
                f"/messenger/channels/{cid}/members/role",
                {"user_id": str(temporary_id), "role": "member", "version": editor["version"]},
                403,
            )
            await request(
                "owner",
                "PUT",
                f"/messenger/channels/{cid}/members/role",
                {"user_id": str(temporary_id), "role": "member", "version": previous_version},
                409,
            )
            check("Редактор не меняет состав, устаревшая версия отклоняется", True)
            blocked_id = uuid4()
            owner_context = TenantContext(QA_TENANT, owner_id, "owner", owner_name)
            async with factory() as locked:
                locked_chat = await locked.scalar(
                    select(Chat)
                    .where(Chat.tenant_id == QA_TENANT, Chat.id == UUID(cid))
                    .with_for_update()
                )
                assert locked_chat is not None
                pending = asyncio.create_task(
                    client.post(
                        f"/messenger/chats/{cid}/messages",
                        headers=headers["member"],
                        json={
                            "client_message_id": str(blocked_id),
                            "body": prefix + " запрещённая гонка",
                        },
                    )
                )
                waiting = False
                for _ in range(30):
                    async with factory() as observer:
                        waiting = bool(
                            await observer.scalar(
                                text(
                                    "SELECT count(*) FROM pg_stat_activity WHERE "
                                    "datname=current_database() AND usename=current_user AND "
                                    "wait_event_type='Lock' AND query LIKE '%messenger_chats%'"
                                )
                            )
                        )
                    if waiting:
                        break
                    await asyncio.sleep(0.1)
                await service.set_channel_role(
                    locked, owner_context, UUID(cid), temporary_id, "member", locked_chat.version
                )
            blocked = await pending
            check(
                "Понижение ожидающего блокировки редактора запрещает публикацию",
                waiting
                and blocked.status_code == 403
                and blocked.json()["error"]["code"] == "channel_publication_forbidden",
            )
            await request("member", "POST", f"/messenger/chats/{cid}/messages", editor_message, 403)
            check("Пониженный редактор не повторяет даже прежнюю публикацию", True)
            history = await request("member", "GET", f"/messenger/chats/{cid}/timeline")
            check(
                "После понижения история по-прежнему читается",
                not history["can_send"]
                and any(row["id"] == repeated[0]["id"] for row in history["items"]),
            )
            async with factory() as tenant:
                check(
                    "Запрещённая публикация не сохранилась",
                    not await tenant.scalar(
                        text(
                            "SELECT count(*) FROM messenger_chat_entries WHERE tenant_id=:tid AND "
                            "client_message_id=:mid"
                        ),
                        {"tid": QA_TENANT, "mid": blocked_id},
                    ),
                )
            await role(cid, temporary_id, "editor")
            await request(
                "owner", "POST", f"/messenger/chats/{cid}/members", {"user_id": str(admin_id)}, 204
            )
            admin_view = await request("admin", "GET", f"/messenger/chats/{cid}")
            await request(
                "admin",
                "POST",
                f"/messenger/chats/{cid}/messages",
                {"client_message_id": str(uuid4()), "body": "Нет права публикации"},
                403,
            )
            check(
                "Администратор организации остаётся подписчиком канала",
                not admin_view["can_send"] and not admin_view["can_manage"],
            )
            await role(cid, admin_id, "editor")
            await request("owner", "POST", f"/messenger/chats/{cid}/leave", expected=409)
            check("Владелец не оставляет участников без передачи владения", True)
            await request(
                "owner",
                "POST",
                f"/messenger/chats/{cid}/owner",
                {"user_id": str(temporary_id)},
                204,
            )
            owner_view = await current(cid)
            await request(
                "owner",
                "POST",
                f"/messenger/chats/{cid}/messages",
                {"client_message_id": str(uuid4()), "body": "Прежний владелец"},
                403,
            )
            check(
                "Прежний владелец становится подписчиком",
                not owner_view["can_send"] and not owner_view["can_manage"],
            )
            await request(
                "owner", "POST", f"/organizations/members/{temporary_id}/deactivate", expected=204
            )
            await request("member", "GET", f"/messenger/chats/{cid}/timeline", expected=403)
            await request("owner", "POST", f"/messenger/chats/{cid}/claim-owner", expected=403)
            check("Отключение владельца не повышает подписчика до владельца", True)
            recovery = await request("admin", "GET", f"/messenger/chats/{cid}")
            await request("admin", "POST", f"/messenger/chats/{cid}/claim-owner", expected=204)
            check(
                "Действующий редактор восстанавливает управление",
                recovery["can_claim_ownership"]
                and (await request("admin", "GET", f"/messenger/chats/{cid}"))["can_manage"],
            )
            await request(
                "admin", "POST", f"/messenger/chats/{cid}/owner", {"user_id": str(owner_id)}, 204
            )
            check(
                "Владение возвращено действующему первоначальному владельцу",
                (await current(cid))["can_manage"],
            )
            channels = await request(
                "owner", "GET", "/messenger/channels?search=" + prefix.replace(" ", "%20")
            )
            ordinary = await request(
                "owner", "GET", "/messenger/chats?search=" + prefix.replace(" ", "%20")
            )
            common = await request(
                "owner", "GET", "/workspace/discussions?search=" + prefix.replace(" ", "%20")
            )
            check(
                "Канал присутствует в Каналах и Все, но не в Чатах",
                cid in [row["id"] for row in channels["items"]]
                and not ordinary["items"]
                and cid in [row["id"] for row in common["items"]],
            )
            await request(
                "admin", "PUT", f"/messenger/chats/{cid}/archive", {"archived": True}, 204
            )
            hidden = await request(
                "admin", "GET", "/messenger/channels?search=" + prefix.replace(" ", "%20")
            )
            check(
                "Скрытие канала действует только для текущего участника",
                not hidden["items"] and (await current(cid))["id"] == cid,
            )
            await request(
                "owner",
                "POST",
                f"/messenger/chats/{cid}/messages",
                {"client_message_id": str(uuid4()), "body": prefix + " возврат канала"},
                201,
            )
            unhidden = await request(
                "admin", "GET", "/messenger/channels?search=" + prefix.replace(" ", "%20")
            )
            check(
                "Новая публикация возвращает скрытый канал",
                cid in [row["id"] for row in unhidden["items"]],
            )
            group = await request(
                "owner",
                "POST",
                "/messenger/chats/groups",
                {"name": prefix + " группа", "member_ids": [str(admin_id)]},
                201,
            )
            gid = group["id"]
            ids.append(gid)
            group_view = await request("admin", "GET", f"/messenger/chats/{gid}")
            await request(
                "admin",
                "POST",
                f"/messenger/chats/{gid}/messages",
                {"client_message_id": str(uuid4()), "body": prefix + " обычная группа"},
                201,
            )
            await request(
                "owner",
                "PUT",
                f"/messenger/channels/{gid}/members/role",
                {"user_id": str(admin_id), "role": "editor", "version": group["version"]},
                422,
            )
            check(
                "Прежняя группа сохраняет публикации участников и не принимает роли канала",
                group_view["can_send"],
            )
            rollback_id = uuid4()
            async with factory() as tenant:

                async def fail_commit() -> None:
                    await tenant.flush()
                    raise RuntimeError("Контролируемый отказ фиксации")

                with patch.object(tenant, "commit", fail_commit):
                    try:
                        await timeline.send_message(
                            tenant,
                            owner_context,
                            UUID(cid),
                            DiscussionMessageCreate(
                                client_message_id=rollback_id, body=prefix + " откат публикации"
                            ),
                        )
                    except RuntimeError:
                        await tenant.rollback()
                    else:
                        raise AssertionError("Отказ фиксации не возник")
            async with factory() as tenant:
                check(
                    "Ошибка фиксации откатывает публикацию",
                    not await tenant.scalar(
                        text(
                            "SELECT count(*) FROM messenger_chat_entries WHERE tenant_id=:tid AND "
                            "client_message_id=:mid"
                        ),
                        {"tid": QA_TENANT, "mid": rollback_id},
                    ),
                )
                details = await tenant.scalars(
                    text(
                        "SELECT details::text FROM audit_log WHERE tenant_id=:tid AND action LIKE "
                        "'messenger.%'"
                    ),
                    {"tid": QA_TENANT},
                )
                check(
                    "Аудит не раскрывает названия и содержание каналов",
                    all(prefix not in row for row in details),
                )
            await request("admin", "POST", f"/messenger/chats/{gid}/leave", expected=204)
            await request("owner", "POST", f"/messenger/chats/{gid}/leave", expected=204)
            await request("admin", "POST", f"/messenger/chats/{cid}/leave", expected=204)
            await request(
                "owner", "DELETE", f"/messenger/chats/{cid}/members/{temporary_id}", expected=204
            )
            await request("owner", "POST", f"/messenger/chats/{cid}/leave", expected=204)
            check("Проверочные каналы и группа закрыты без удаления истории", True)
        result["passed"] = True
    except Exception as error:
        result["error_type"] = type(error).__name__
        save()
        raise
    finally:
        async with get_core_session_factory()() as core:
            user = await core.get(User, temporary_id)
            membership = await core.scalar(
                select(Membership).where(
                    Membership.tenant_id == QA_TENANT, Membership.user_id == temporary_id
                )
            )
            if user:
                user.is_active = False
            if membership:
                membership.is_active = False
            await core.commit()
            result["temporary_account_disabled"] = bool(
                user and not user.is_active and membership and not membership.is_active
            )
        result["created_chat_ids"] = ids
        result["completed_at"] = datetime.now(UTC).isoformat()
        save()
        await resolver.dispose()
        await dispose_core_database()
    print(
        f"Приёмка каналов: {len(result['checks'])} проверок. Результат: {result['passed']}. "
        "Прежняя проверочная запись отключена."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--approved", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.plan, args.output, args.approved))
