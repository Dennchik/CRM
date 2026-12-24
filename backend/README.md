# Backend Crystal CRM

Backend создаётся как модульный монолит на FastAPI.

## Локальная настройка

Требуется Python 3.12 или 3.13.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Перед запуском укажите корректный `CRYSTAL_DATABASE_URL` в `.env`. Целевая СУБД проекта — PostgreSQL 18. Для аутентификации задайте `CRYSTAL_SECRET_KEY` (случайная строка не короче 32 байт); срок действия access-токена задаётся `CRYSTAL_ACCESS_TOKEN_EXPIRE_MINUTES` (по умолчанию 15 минут), срок жизни refresh-сессии — `CRYSTAL_REFRESH_TOKEN_EXPIRE_DAYS` (по умолчанию 30 дней). В production задайте `CRYSTAL_COOKIE_SECURE=true` (refresh-cookie передаётся только по HTTPS).

## Запуск

```powershell
uvicorn app.main:app --reload
```

Проверки доступности:

- `GET /api/v1/health/live` — приложение запущено.
- `GET /api/v1/health/ready` — приложение и база данных готовы к работе.

Аутентификация и контекст организации:

- `POST /api/v1/auth/register` — регистрация организации и пользователя-владельца, возвращает access-JWT и устанавливает refresh-cookie.
- `POST /api/v1/auth/login` — вход по email и паролю, возвращает access-JWT и устанавливает refresh-cookie.
- `POST /api/v1/auth/refresh` — обновление access-токена по refresh-cookie с ротацией refresh-токена; требует заголовок `X-Requested-With: XMLHttpRequest`.
- `POST /api/v1/auth/logout` — отзыв семьи сессий и очистка refresh-cookie (204); требует заголовок `X-Requested-With: XMLHttpRequest`.
- `GET /api/v1/auth/me` — текущий пользователь и его членство (заголовок `Authorization: Bearer <token>`).
- `GET /api/v1/organizations/current` — организация подтверждённого контекста (дополнительно заголовок `X-Tenant-ID`; членство проверяется сервером).
- `GET /api/v1/audit/logs` — журнал аудита текущей организации: пагинация `limit`/`offset`, сортировка `sort_by`/`order` (белый список `created_at`, `action`), фильтр `action`; требуется право `audit.view`.

Компании (этап 3, первый CRM-модуль):

- `GET /api/v1/companies` — список компаний организации: пагинация, сортировка (`name`, `created_at`, `updated_at`), поиск по названию `search`; право `company.view`.
- `POST /api/v1/companies` — создание компании (201); право `company.manage`.
- `GET /api/v1/companies/{id}` — карточка компании; право `company.view`.
- `PATCH /api/v1/companies/{id}` — изменение компании (частичное, только переданные поля); право `company.manage`.
- `DELETE /api/v1/companies/{id}` — физическое удаление (204); право `company.delete`.
- Аудит: `company.created`, `company.updated`, `company.deleted` в той же транзакции; чужая организация получает 404 `company_not_found` на карточку/изменение/удаление.

Контакты и связи с компаниями (этап 3, пункт 2):

- `GET /api/v1/contacts` — список контактов: пагинация, сортировка (`full_name`, `created_at`, `updated_at`), поиск `search`; право `contact.view`.
- `POST /api/v1/contacts` — создание (201); `GET /api/v1/contacts/{id}` — карточка со списком связанных компаний; `PATCH` — изменение; `DELETE` — удаление (204). Права: `contact.view`, `contact.manage`, `contact.delete` (удаление — owner/admin).
- `POST /api/v1/contacts/{id}/companies` — связь с компанией (`company_id`, опциональная `role`); повторная связь — 409 `contact_link_exists`; компания чужой организации — 404 `company_not_found`.
- `DELETE /api/v1/contacts/{id}/companies/{link_id}` — удаление связи (204); отсутствующая связь — 404 `contact_link_not_found`.
- `GET /api/v1/contacts/by-company/{company_id}` — контактные лица компании (для карточки компании).
- Аудит: `contact.created`, `contact.updated`, `contact.deleted`, `contact.link_added`, `contact.link_removed`.

Лиды (этап 3, пункт 3):

- `GET /api/v1/leads` — список лидов: пагинация, сортировка (`title`, `status`, `created_at`, `updated_at`), поиск `search`, фильтр `status`; право `lead.view`.
- `POST /api/v1/leads` — создание (201); `GET /api/v1/leads/{id}` — карточка; `PATCH` — изменение; `DELETE` — удаление (204). Права: `lead.view`, `lead.manage`, `lead.delete` (удаление — owner/admin).
- Статусы лида: `new`, `in_progress`, `qualified`, `converted`, `rejected` (CHECK-ограничение в БД и Literal в схемах); связи `company_id`/`contact_id` опциональны, ссылаются только на сущности своей организации (иначе 404), при удалении компании/контакта связь обнуляется (SET NULL).
- Аудит: `lead.created`, `lead.updated`, `lead.deleted`.

Сделки и воронки продаж (этап 3, пункт 4):

- `GET /api/v1/pipelines` — воронки организации со списком этапов (сортировка по `position`); `POST` — создание (без `stages` — со стандартными этапами «Новый / В работе / Предложение / Переговоры / Выиграна / Проиграна»); `GET /{id}`, `PATCH` (переименование), `DELETE` (204). Права: чтение `deal.view`, изменение `deal.manage`, удаление `deal.delete`.
- `POST /api/v1/pipelines/{id}/stages` — этап (`name`, опциональный `outcome` = `won`/`lost`); `PATCH /api/v1/pipelines/{id}/stages/{stage_id}` — изменение имени/исхода (явный `null` в `outcome` снимает флаг); `DELETE` — удаление (204). Удаление этапа или воронки со сделками — 409 `stage_has_deals` / `pipeline_has_deals` (FK сделки на этап — RESTRICT).
- `GET /api/v1/deals` — список сделок: пагинация, сортировка (`title`, `status`, `amount`, `created_at`, `updated_at`), поиск `search`, фильтры `status` и `pipeline_id`; право `deal.view`.
- `POST /api/v1/deals` — создание (201; обязательный `stage_id` своей организации, иначе 404 `stage_not_found`); `GET /{id}` — карточка с именами этапа/воронки/компании/контакта/лида; `PATCH` — изменение; `DELETE` — удаление (204). Права: `deal.view`, `deal.manage`, `deal.delete` (удаление — owner/admin).
- Статус сделки (`open`/`won`/`lost`) клиентом не задаётся: он производен от этапа — перенос на won/lost-этап закрывает сделку, возврат на обычный этап открывает. Связи `company_id`/`contact_id`/`lead_id` опциональны, только своей организации (иначе 404), при удалении обнуляются (SET NULL).
- При регистрации организации автоматически создаётся воронка по умолчанию «Воронка продаж» с шестью стандартными этапами; существующие организации заполнены сидом миграции `0007_deals`.
- Аудит: `pipeline.created`, `pipeline.updated`, `pipeline.deleted`, `stage.created`, `stage.updated`, `stage.deleted`, `deal.created`, `deal.updated`, `deal.deleted`.

История переходов сделок (этап 3, пункт 5):

- `GET /api/v1/deals/{id}/history` — хронология переходов сделки между этапами (`ListQuery`, сортировка только `created_at`, по умолчанию `desc`); право `deal.view`; чужая или удалённая сделка — 404 `deal_not_found`.
- Переходы пишутся автоматически: создание сделки (запись без исходного этапа) и фактическая смена этапа при `PATCH` (переименование или перенос на тот же этап записи не создаёт).
- Таблица `deal_transitions` хранит снимки названий этапов (`from_stage_name`/`to_stage_name`), итоговый статус (`to_status`) и автора (`actor_id` + снимок `actor_name`): история остаётся читаемой после переименования/удаления этапа или пользователя; при удалении сделки каскадно удаляются её переходы.

Ответственные, участники и наблюдатели (этап 3, пункт 6):

- `Deal.owner_id` — ответственный сделки: один активный сотрудник организации (иначе 404 `member_not_found`), снимается при удалении пользователя (SET NULL); в ответах присутствует `owner_name`.
- `GET /api/v1/deals/{id}/participants` — список участников сделки с именами пользователей; `POST /api/v1/deals/{id}/participants` — добавление (`user_id`, `role` = `participant`/`observer`, CHECK в БД); `DELETE /api/v1/deals/{id}/participants/{participant_id}` — исключение (204). Права: чтение `deal.view`, изменение `deal.manage`. Повтор — 409 `participant_exists` (уникальность `tenant_id+deal_id+user_id`), не сотрудник организации — 404 `member_not_found`, несуществующая связь — 404 `participant_not_found`.
- `GET /api/v1/organizations/members` — активные сотрудники текущей организации (`user_id`, `full_name`, `role_code`); право `organization.view`.
- При удалении сделки участники удаляются каскадно; операции фиксируются в аудите (`deal.participant_added`, `deal.participant_removed`).

Задачи и активности (этап 3, пункт 7):

- `GET /api/v1/tasks` — список задач: пагинация, сортировка (`title`, `status`, `priority`, `due_date`, `created_at`, `updated_at`, `owner_name`, `creator_name`, `project_name`, `tag_name` — по первому по имени тегу), поиск `search`, фильтры `status`, `priority`, `deal_id`; право `task.view`. `POST` — создание (201), `GET /{id}`, `PATCH`, `DELETE` (204); права `task.view`/`task.manage`/`task.delete` (удаление — owner/admin).
- `GET /api/v1/organizations/members/{user_id}/avatar` — фотография сотрудника (JPEG; 404 `member_not_found` для постороннего, 404 если аватар не загружен); право `organization.view`. Используется списком задач для аватаров в колонках «Постановщик»/«Исполнитель» (инициалы — запасной вариант).
- Статусы задачи: `open`, `in_progress`, `review`, `deferred`, `done`, `canceled`; приоритеты: `low`, `normal`, `high` (CHECK в БД и Literal в схемах). Поле `completed_at` проставляется автоматически при переходе в `done` и снимается при возврате из `done`.
- Рабочие атрибуты (миграция `0016_task_time_pinning`): `time_spent_minutes` (общее затраченное время, CHECK `>= 0`, вносится вручную), `is_pinned` (закреплённые задачи идут выше любой сортировки — первый ключ `ORDER BY is_pinned DESC`), `is_muted` (флаг отключения уведомлений, сохраняется; применится с появления уведомлений). Все три доступны в `POST`/`PATCH` и ответах.
- Проекты и теги (миграция `0017_task_projects_tags`): `POST /api/v1/tasks/{id}/project` `{name}` — назначение проекта get-or-create по имени без учёта регистра (уникальность `tenant+name`), `DELETE /api/v1/tasks/{id}/project` — снятие; `POST /api/v1/tasks/{id}/tags` `{name}` — добавление тега get-or-create (1–100 символов, иначе 422 `tag_name_invalid`; пустое имя проекта — 422 `project_name_required`), `DELETE /api/v1/tasks/{id}/tags/{tag_id}` — удаление связки (404 `task_tag_not_found`). Обе группы эндпоинтов требуют `task.manage` и возвращают обновлённую задачу/список тегов. Связь задачи с проектом — `tasks.project_id` (SET NULL), теги — таблица `task_tags` (CASCADE с обеих сторон). В ответах задачи — `project_id`/`project_name` и `tags` (отсортированы по имени). Аудит: `task.project_set`, `task.project_cleared`, `task.tag_added`, `task.tag_removed`.
- Связи `owner_id` (исполнитель — активный сотрудник, иначе 404 `member_not_found`), `deal_id`, `company_id`, `contact_id`, `lead_id` опциональны, только своей организации (иначе 404), при удалении обнуляются (SET NULL). В ответах — имена `owner_name`, `deal_title`, `company_name`, `contact_name`, `lead_title`.
- `GET /api/v1/activities` — лента взаимодействий (сортировка `happened_at`/`kind`/`created_at`, фильтры `kind`, `deal_id`, `company_id`); `POST /api/v1/activities` — регистрация (`kind` = `call`/`email`/`meeting`/`note`/`other`, `description`, опциональные связи, `happened_at` по умолчанию — текущий момент); `DELETE /api/v1/activities/{id}` — удаление (право `activity.delete`, owner/admin). Автор сохраняется снимком `author_name`.
- Аудит: `task.created`, `task.updated`, `task.deleted`, `activity.created`, `activity.deleted`.

История взаимодействий и комментарии (этап 3, пункт 8, объём MVP):

- `GET /api/v1/comments` — комментарии сущности; обязателен ровно один фильтр `deal_id`/`company_id`/`contact_id`/`lead_id` (иначе 422 `comment_scope_required`); сортировка `created_at`. `POST /api/v1/comments` — добавление (`body` 1–4000 + ровно одна цель, иначе 422); `DELETE /api/v1/comments/{id}` — удаление (204, право `comment.delete` — owner/admin).
- Комментарием может быть только одна сущность (CHECK `ck_comments_single_target` в БД и валидатор в схеме); цель проверяется на принадлежность организации (404), при удалении сущности комментарии каскадно удаляются (CASCADE). Автор — снимок `author_name` (SET NULL при удалении пользователя).
- История взаимодействий в карточке сделки строится из ленты активностей (`/activities?deal_id=`), истории переходов этапов (`/deals/{id}/history`) и комментариев (`/comments?deal_id=`); единая смешанная лента — кандидат этапа 4 («центр событий»).
- Аудит: `comment.created`, `comment.deleted`.

Роли и права (RBAC-минимум): `owner`, `admin`, `member` задаются в членстве; наборы прав описаны в `app/modules/identity_access/permissions.py`. Проверка прав централизована зависимостью `require_permission` поверх подтверждённого tenant-контекста; неизвестная роль не имеет прав. Компании: просмотр и изменение доступны всем ролям, удаление — только `owner` и `admin`.

Ошибки возвращаются в едином формате `{"error": {"code", "message"}}`.

Базовые контракты и общие механизмы данных (этап 2):

- Идентификаторы сущностей — UUID v4; сущности организаций наследуют `TenantEntityMixin` (`app/db/mixins.py`): `id`, `tenant_id` (FK organizations, CASCADE), `created_at`, `updated_at`. Составные индексы и ограничения уникальности сущностей обязаны включать `tenant_id`.
- Удаление сущностей физическое; значимые операции и удаления фиксируются в аудите в той же транзакции.
- Списочные запросы используют `ListQuery` (`app/core/schemas.py`): `limit` (1–200, по умолчанию 50), `offset` (≥0), `sort_by` (белый список полей эндпоинта), `order` (`asc`/`desc`, по умолчанию `desc`). Вне белого списка — 422 `invalid_sort`; при равных значениях поля сортировки порядок детерминирован вторым ключом по `id`.
- Списочные ответы используют единый контракт `ListResponse`: `{items, total, limit, offset}`.
- Фильтры — явные типизированные параметры эндпоинтов (например, `action` у аудита); универсальный JSON-фильтр не вводится.
- CRUD-правила: бизнес-логика в сервисах модулей, HTTP-обработчики тонкие; операции только в подтверждённом tenant-контексте и через `require_permission`; валидация внешних контрактов — Pydantic на границе; изменения схемы — только Alembic.
- Референсный потребитель механизмов — эндпоинт аудита; новые модули этапа 3 подключают те же схемы и хелпер `apply_list_options` (`app/core/query.py`).

Жизненный цикл сессии:

- Access-токен (JWT HS256) короткоживущий и хранится клиентом только в памяти; постоянное хранение — refresh-cookie `crystal_refresh` (`HttpOnly`, `SameSite=Strict`, `Path=/api/v1/auth`, `Secure` в production).
- Вместе с refresh-cookie ставится несекретная метка `crystal_session_hint` (`Path=/`, без `HttpOnly`): клиент проверяет её перед запросом refresh и не шлёт заведомо лишние запросы у гостей и после выхода; при выходе метка очищается вместе с refresh-cookie.
- Refresh-токен — opaque-строка, в БД (`auth_sessions`) хранится только её SHA-256-хеш. При каждом обновлении токен ротируется: прежняя строка отзывается, новая входит в ту же семью сессий.
- Повторное использование отозванного refresh-токена трактуется как компрометация: отзывается вся семья сессий входа, событие фиксируется в аудите (`auth.session_reuse`).
- Выход отзывает семью сессий (`auth.logout` в аудите); после выхода refresh недоступен (401 `invalid_refresh`).
- Cookie-эндпоинты (`refresh`, `logout`) дополнительно требуют кастомный заголовок `X-Requested-With`, что блокирует кросс-доменные запросы без CORS-preflight; вместе с `SameSite=Strict` это защита от CSRF.

Аудит и ограничение частоты:

- Значимые действия фиксируются в `audit_log` в той же транзакции, что и операция: `organization.registered`, `auth.login_success`, `auth.login_failure`, `auth.logout`, `auth.session_reuse`.
- `POST /api/v1/auth/login` — не более 10 попыток за 5 минут с одного IP; `POST /api/v1/auth/register` — не более 5 за 5 минут; `POST /api/v1/auth/refresh` — не более 60 за 5 минут. При превышении — 429 `rate_limited`. Лимитер хранит скользящие окна в памяти процесса (монолит с одним экземпляром); при горизонтальном масштабировании переносится в Redis.

## Миграции и проверки

```powershell
alembic upgrade head
pytest
ruff check .
ruff format --check .
mypy app
```

Первая миграция создаёт организации, пользователей и членство пользователей в организациях. Учётная запись пользователя глобальная, доступ к организации задаётся через членство.

Тесты используют реальную PostgreSQL: база `crystal_crm_test` на том же сервере (URL выводится из `CRYSTAL_DATABASE_URL` заменой имени базы; переопределяется переменной `CRYSTAL_TEST_DATABASE_URL`). Миграции применяются к тестовой базе автоматически; тесты покрывают аутентификацию, tenant-изоляцию, ограничения целостности и цикл миграций. CI-проверки настроены в `.github/workflows/ci.yml`.
