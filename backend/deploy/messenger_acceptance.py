"""Приёмка переписки только в согласованной организации P1.4; реквизиты остаются в памяти."""

import argparse
import asyncio
import json
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select, text

from app.core.config import get_settings
from app.core.database import dispose_core_database, get_core_engine, get_core_session_factory
from app.core.security import create_access_token, hash_password
from app.core.tenant import TenantContext
from app.modules.messenger import service, timeline
from app.modules.messenger.models import Chat
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from app.platform_core.identity.models import Membership, Organization, User
from app.platform_core.workspace.contracts import DiscussionMessageCreate

QA_TENANT = UUID("f43d31eb-9ff4-4afa-84bc-d797bdfba551")


async def run(output: Path, approved: bool) -> None:
    if not approved:
        raise ValueError("Требуется отдельное разрешение пользователя и --approved.")
    url = get_core_engine().url
    if url.host not in {"localhost", "127.0.0.1"} or url.port != 5434:
        raise ValueError("Разрешён только локальный сервер.")
    result: dict[str, Any] = {
        "started_at": datetime.now(UTC).isoformat(),
        "tenant_id": str(QA_TENANT),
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

    suffix = uuid4().hex[:10]
    prefix = f"Приёмка чатов {suffix}"
    resolver = create_tenant_database_resolver(get_settings())
    temporary_id = uuid4()
    owner_id: UUID | None = None
    async with get_core_session_factory()() as core:
        organization = await core.get(Organization, QA_TENANT)
        if organization is None or organization.slug != "wms-p14-5645c742eb":
            raise ValueError("Это не согласованная приёмочная организация.")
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
        outsider = next(user for user, role in actors if role == "admin")
        owner_id = owner.id
        outsider_id = outsider.id
        owner_name = owner.full_name
        temporary = User(
            id=temporary_id,
            email=f"p51-chat-{suffix}@example.invalid",
            password_hash=hash_password(secrets.token_urlsafe(48)),
            full_name=prefix,
            is_active=True,
        )
        core.add(temporary)
        await core.flush()
        core.add(
            Membership(
                tenant_id=QA_TENANT, user_id=temporary_id, role_code="member", is_active=True
            )
        )
        await core.commit()
    result["temporary_user_id"] = str(temporary_id)
    result["owner_id"] = str(owner_id)
    result["outsider_admin_id"] = str(outsider_id)
    save()
    factory = await resolver.get_background_session_factory(QA_TENANT)
    headers = {
        actor: {
            "Authorization": f"Bearer {create_access_token(uid)}",
            "X-Tenant-ID": str(QA_TENANT),
        }
        for actor, uid in (("owner", owner_id), ("member", temporary_id), ("outsider", outsider_id))
    }
    chats: list[str] = []
    try:
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8001/api/v1", timeout=30) as client:

            async def request(
                actor: str, method: str, path: str, data: Any = None, expected: int = 200
            ) -> Any:
                response = await client.request(method, path, headers=headers[actor], json=data)
                if response.status_code != expected:
                    # Тело ответа и реквизиты не попадают в протокол.
                    raise AssertionError(
                        f"{method} {path}: {response.status_code}, ожидалось {expected}"
                    )
                return response.json() if response.content else None

            catalog = await request("owner", "GET", "/organizations/current/product-access")
            check(
                "Продукт активен и объявляет права переписки",
                any(
                    row["product_code"] == "messenger"
                    and row["available"]
                    and "messenger.send" in row["permissions"]
                    for row in catalog
                ),
            )
            pair = await asyncio.gather(
                request(
                    "owner", "POST", "/messenger/chats/direct", {"user_id": str(temporary_id)}, 201
                ),
                request(
                    "member", "POST", "/messenger/chats/direct", {"user_id": str(owner_id)}, 201
                ),
            )
            direct = pair[0]["id"]
            chats.append(direct)
            check(
                "Встречное конкурентное создание личного чата возвращает одну беседу",
                pair[1]["id"] == direct,
            )
            group = await request(
                "owner",
                "POST",
                "/messenger/chats/groups",
                {"name": prefix + " группа", "member_ids": [str(temporary_id)]},
                201,
            )
            gid = group["id"]
            chats.append(gid)
            check(
                "Группа создана с двумя участниками и владельцем",
                group["member_count"] == 2 and group["can_manage"],
            )
            await request(
                "owner", "POST", "/messenger/chats/direct", {"user_id": str(owner_id)}, 422
            )
            check("Личный чат с самим собой запрещён", True)
            await request(
                "owner",
                "POST",
                "/messenger/chats/groups",
                {"name": " ", "member_ids": [str(temporary_id)]},
                422,
            )
            await request(
                "owner",
                "POST",
                "/messenger/chats/groups",
                {"name": "Группа", "member_ids": [str(temporary_id)], "tenant_id": str(uuid4())},
                422,
            )
            check("Пустое название и подмена организации отклоняются", True)
            for path in (
                f"/messenger/chats/{gid}",
                f"/messenger/chats/{gid}/members",
                f"/messenger/chats/{gid}/timeline",
                f"/messenger/chats/{direct}",
            ):
                await request("outsider", "GET", path, expected=404)
            check("Администратор без участия не читает карточку, состав и переписку", True)
            invisible = await request(
                "outsider",
                "GET",
                "/workspace/discussions?limit=10&search="
                + httpx.QueryParams({"q": prefix})["q"].replace(" ", "%20"),
            )
            check(
                "Чужие беседы отсутствуют в общем списке и его счётчике",
                invisible["total"] == 0 and not invisible["items"],
            )
            before = await request("member", "GET", f"/messenger/chats/{gid}/timeline")
            check(
                "Чужое действие создания учитывается непрочитанным",
                before["attention"]["unread_count"] == 1,
            )
            message_id = str(uuid4())
            message = {
                "client_message_id": message_id,
                "body": prefix + " сообщение",
                "mention_ids": [str(temporary_id)],
            }
            messages = await asyncio.gather(
                request("owner", "POST", f"/messenger/chats/{gid}/messages", message, 201),
                request("owner", "POST", f"/messenger/chats/{gid}/messages", message, 201),
            )
            check(
                "Конкурентная повторная отправка не создаёт дубликат",
                messages[0]["id"] == messages[1]["id"],
            )
            position = messages[0]["position"]
            await request(
                "owner",
                "POST",
                f"/messenger/chats/{gid}/messages",
                {**message, "body": "Изменённый текст"},
                409,
            )
            await request(
                "owner",
                "POST",
                f"/messenger/chats/{gid}/messages",
                {**message, "mention_ids": []},
                409,
            )
            check("Подмена тела и адресатов повторной команды запрещена", True)
            for who in (owner_id, outsider_id):
                await request(
                    "owner",
                    "POST",
                    f"/messenger/chats/{gid}/messages",
                    {
                        "client_message_id": str(uuid4()),
                        "body": "Проверка адресата",
                        "mention_ids": [str(who)],
                    },
                    422,
                )
            check("Упоминания себя и постороннего отклоняются", True)
            for method, path, data in (
                (
                    "POST",
                    f"/messenger/chats/{gid}/messages",
                    {"client_message_id": str(uuid4()), "body": "Недопустимая запись"},
                ),
                ("PUT", f"/messenger/chats/{gid}/read", {"position": position}),
            ):
                await request("outsider", method, path, data, 404)
            check("Посторонний администратор не пишет и не меняет прочтение", True)
            member_timeline = await request("member", "GET", f"/messenger/chats/{gid}/timeline")
            check(
                "Упоминание адресовано участнику и учитывается один раз",
                member_timeline["attention"]["mention_count"] == 1
                and sum(
                    row.get("client_message_id") == message_id for row in member_timeline["items"]
                )
                == 1,
            )
            read = await request(
                "member", "PUT", f"/messenger/chats/{gid}/read", {"position": position}
            )
            check(
                "Прочтение очищает личные счётчики",
                read["read_position"] == position
                and read["unread_count"] == 0
                and read["mention_count"] == 0,
            )
            older = member_timeline["items"][0]["position"]
            read = await request(
                "member", "PUT", f"/messenger/chats/{gid}/read", {"position": older}
            )
            check(
                "Запоздалая отметка не уменьшает позицию прочтения",
                read["read_position"] == position,
            )
            dmessage = await request(
                "owner",
                "POST",
                f"/messenger/chats/{direct}/messages",
                {"client_message_id": str(uuid4()), "body": prefix + " личное сообщение"},
                201,
            )
            await request(
                "member",
                "PUT",
                f"/messenger/chats/{gid}/read",
                {"position": dmessage["position"]},
                422,
            )
            check("Позиция другой беседы не принимается", True)
            await request(
                "member", "PUT", f"/messenger/chats/{direct}/archive", {"archived": True}, 204
            )
            hidden = await request("member", "GET", "/messenger/chats?limit=100")
            visible = await request("owner", "GET", "/messenger/chats?limit=100")
            archive = await request(
                "member", "GET", "/messenger/chats?limit=100&include_archived=true"
            )
            check(
                "Скрытие личное и история доступна среди скрытых",
                direct not in [row["id"] for row in hidden["items"]]
                and direct in [row["id"] for row in visible["items"]]
                and direct in [row["id"] for row in archive["items"]],
            )
            await request(
                "owner",
                "POST",
                f"/messenger/chats/{direct}/messages",
                {"client_message_id": str(uuid4()), "body": prefix + " возврат в список"},
                201,
            )
            visible = await request("member", "GET", "/messenger/chats?limit=100")
            check(
                "Новое сообщение возвращает скрытый чат в список",
                direct in [row["id"] for row in visible["items"]],
            )
            await request(
                "owner",
                "POST",
                f"/messenger/chats/{gid}/members",
                {"user_id": str(outsider_id)},
                204,
            )
            roster = await request("outsider", "GET", f"/messenger/chats/{gid}/members")
            history = await request("outsider", "GET", f"/messenger/chats/{gid}/timeline")
            check(
                "Новый участник видит состав и всю предыдущую историю",
                len(roster) == 3
                and any(row["id"] == messages[0]["id"] for row in history["items"]),
            )
            await request(
                "outsider",
                "PATCH",
                f"/messenger/chats/{gid}",
                {"name": "Без права владельца", "version": 1},
                403,
            )
            await request(
                "outsider",
                "POST",
                f"/messenger/chats/{gid}/members",
                {"user_id": str(uuid4())},
                403,
            )
            await request("outsider", "POST", f"/messenger/chats/{gid}/claim-owner", expected=409)
            check("Роль администратора не заменяет владение группой", True)
            current = await request("owner", "GET", f"/messenger/chats/{gid}")
            await request(
                "owner",
                "PATCH",
                f"/messenger/chats/{gid}",
                {"name": prefix + " новое имя", "version": current["version"]},
            )
            await request(
                "owner",
                "PATCH",
                f"/messenger/chats/{gid}",
                {"name": "Устаревшая версия", "version": current["version"]},
                409,
            )
            check("Версия защищает переименование от незаметной перезаписи", True)
            await request("owner", "POST", f"/messenger/chats/{gid}/leave", expected=409)
            check("Владелец не выходит, оставляя участников без владельца", True)
            # Проверяем отзыв участия после ожидания настоящей блокировки строки беседы.
            blocked_id = str(uuid4())
            async with factory() as locked:
                await locked.execute(
                    select(Chat)
                    .where(Chat.tenant_id == QA_TENANT, Chat.id == UUID(gid))
                    .with_for_update()
                )
                pending = asyncio.create_task(
                    client.post(
                        f"/messenger/chats/{gid}/messages",
                        headers=headers["member"],
                        json={
                            "client_message_id": blocked_id,
                            "body": prefix + " не должно сохраниться",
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
                await service.remove_member(
                    locked,
                    TenantContext(QA_TENANT, owner_id, "owner", owner_name),
                    UUID(gid),
                    temporary_id,
                )
            blocked = await pending
            check(
                "Ожидавшая блокировки отправка исключённого участника отклонена",
                waiting and blocked.status_code == 404,
            )
            await request("member", "GET", f"/messenger/chats/{gid}/timeline", expected=404)
            check("Исключённый участник не читает историю", True)
            async with factory() as tenant:
                check(
                    "Запрещённое сообщение не попало в базу",
                    not await tenant.scalar(
                        text(
                            "SELECT count(*) FROM messenger_chat_entries WHERE tenant_id=:tid AND "
                            "client_message_id=:mid"
                        ),
                        {"tid": QA_TENANT, "mid": UUID(blocked_id)},
                    ),
                )
            await request(
                "owner",
                "POST",
                f"/messenger/chats/{gid}/members",
                {"user_id": str(temporary_id)},
                204,
            )
            check(
                "Повторное добавление восстанавливает историю",
                bool((await request("member", "GET", f"/messenger/chats/{gid}/timeline"))["items"]),
            )
            # Ошибка фиксации должна откатить сообщение, аудит и личное раскрытие.
            rollback_id = uuid4()
            async with factory() as tenant:

                async def fail_commit() -> None:
                    await tenant.flush()
                    raise RuntimeError("Контролируемый отказ фиксации")

                with patch.object(tenant, "commit", fail_commit):
                    try:
                        await timeline.send_message(
                            tenant,
                            TenantContext(QA_TENANT, owner_id, "owner", owner_name),
                            UUID(gid),
                            DiscussionMessageCreate(
                                client_message_id=rollback_id, body=prefix + " откат"
                            ),
                        )
                    except RuntimeError:
                        await tenant.rollback()
                    else:
                        raise AssertionError("Контролируемый отказ не возник")
            async with factory() as tenant:
                check(
                    "Ошибка фиксации откатывает уже отправленное в базу сообщение",
                    not await tenant.scalar(
                        text(
                            "SELECT count(*) FROM messenger_chat_entries WHERE tenant_id=:tid AND "
                            "client_message_id=:mid"
                        ),
                        {"tid": QA_TENANT, "mid": rollback_id},
                    ),
                )
                audit_rows = await tenant.scalars(
                    text(
                        "SELECT details::text FROM audit_log WHERE tenant_id=:tid AND action LIKE "
                        "'messenger.%'"
                    ),
                    {"tid": QA_TENANT},
                )
                check(
                    "Аудит не раскрывает текст переписки и названия групп",
                    all(prefix not in row for row in audit_rows),
                )
            common = await request(
                "owner",
                "GET",
                "/workspace/discussions?limit=1&search=" + prefix.replace(" ", "%20"),
            )
            check(
                "Общий список разделён на ограниченные страницы",
                len(common["items"]) == 1 and common["total"] == 2 and bool(common["next_cursor"]),
            )
            second = await request(
                "owner",
                "GET",
                "/workspace/discussions?limit=1&search="
                + prefix.replace(" ", "%20")
                + "&cursor="
                + common["next_cursor"],
            )
            check(
                "Следующая страница не повторяет предыдущую",
                len(second["items"]) == 1 and second["items"][0]["id"] != common["items"][0]["id"],
            )
            # Настройки меню меняем только у владельца приёмочной организации и восстанавливаем.
            saved = await request("owner", "GET", "/platform/workspace-preferences")
            peer_saved = await request("outsider", "GET", "/platform/workspace-preferences")
            changed = await request(
                "owner",
                "PUT",
                "/platform/workspace-preferences",
                {
                    "expected_version": saved["version"],
                    "layout": {**saved["layout"], "header_hidden": ["calls", "feed"]},
                },
            )
            again = await request("owner", "GET", "/platform/workspace-preferences")
            peer_again = await request("outsider", "GET", "/platform/workspace-preferences")
            check(
                "Верхнее меню сохраняется на сервере отдельно для пользователя",
                again["layout"]["header_hidden"] == ["calls", "feed"]
                and peer_saved["layout"] == peer_again["layout"],
            )
            await request(
                "owner",
                "PUT",
                "/platform/workspace-preferences",
                {"expected_version": changed["version"], "layout": saved["layout"]},
            )
            check("Исходный вид приёмочного владельца восстановлен", True)
            await request(
                "owner",
                "POST",
                f"/messenger/chats/{gid}/owner",
                {"user_id": str(temporary_id)},
                204,
            )
            current = await request("owner", "GET", f"/messenger/chats/{gid}")
            await request(
                "owner",
                "PATCH",
                f"/messenger/chats/{gid}",
                {"name": "Без владения", "version": current["version"]},
                403,
            )
            check(
                "Передача владения отзывает управление у прежнего владельца",
                not current["can_manage"],
            )
            await request(
                "owner", "POST", f"/organizations/members/{temporary_id}/deactivate", expected=204
            )
            await request("member", "GET", f"/messenger/chats/{gid}/timeline", expected=403)
            check("Отключение в организации немедленно закрывает переписку", True)
            current = await request("owner", "GET", f"/messenger/chats/{gid}")
            check(
                "Действующий участник видит восстановление владения", current["can_claim_ownership"]
            )
            await request("owner", "POST", f"/messenger/chats/{gid}/claim-owner", expected=204)
            current = await request("owner", "GET", f"/messenger/chats/{gid}")
            check("У группы снова есть действующий владелец", current["can_manage"])
            await request("outsider", "POST", f"/messenger/chats/{gid}/leave", expected=204)
            await request(
                "owner", "DELETE", f"/messenger/chats/{gid}/members/{temporary_id}", expected=204
            )
            await request("owner", "POST", f"/messenger/chats/{gid}/leave", expected=204)
            await request(
                "owner", "PUT", f"/messenger/chats/{direct}/archive", {"archived": True}, 204
            )
            check("Проверочные беседы убраны из активных списков без удаления истории", True)
        result["passed"] = True
    except Exception as error:
        result["error_type"] = type(error).__name__
        save()
        raise
    finally:
        async with get_core_session_factory()() as core:
            member = await core.scalar(
                select(Membership).where(
                    Membership.tenant_id == QA_TENANT, Membership.user_id == temporary_id
                )
            )
            user = await core.get(User, temporary_id)
            if member:
                member.is_active = False
            if user:
                user.is_active = False
            await core.commit()
            result["temporary_account_disabled"] = bool(
                user and not user.is_active and member and not member.is_active
            )
        result["chat_ids"] = chats
        result["completed_at"] = datetime.now(UTC).isoformat()
        save()
        await resolver.dispose()
        await dispose_core_database()
    print(
        f"Приёмка: {len(result['checks'])} проверок. Результат: {result['passed']}. "
        "Новая учётная запись отключена."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--approved", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.output, args.approved))
