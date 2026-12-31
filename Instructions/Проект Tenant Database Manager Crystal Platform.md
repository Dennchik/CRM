# Управление базами данных организаций Crystal Platform (TDM (Tenant Database Manager — менеджер баз данных организаций) — Tenant Database Manager, подсистема создания, подключения, обслуживания и переноса баз данных организаций)

**Статус:** базовая версия реализации 0.2 — технические параметры по умолчанию зафиксированы; промышленный ввод в эксплуатацию разрешается только после прохождения обязательных проверок.  
**Дата:** 28.12.2026  
**Область:** общее ядро платформы (Platform Core — общие механизмы учётных записей, организаций и доступа), менеджер баз данных организаций (Tenant Database Manager — подсистема создания, подключения, обслуживания и переноса баз), серверная инфраструктура приложения, обновление структуры баз и эксплуатационные операции.  
**Источник архитектурных решений:** `Архитектура ядра Crystal Platform.md`, разделы 2.3 и 5.3–5.4.

> **Правило терминологии для всего документа, включая исторические разделы и таблицы:** каждое употребление сокращения, аббревиатуры, англоязычного технического термина и названия компонента сопровождается рядом полной расшифровкой и коротким русским объяснением назначения. Расшифровка повторяется при каждом употреблении, а не только при первом упоминании или в глоссарии. Это правило распространяется на заголовки, таблицы, списки, примечания, примеры и все последующие разделы. Точные имена кода, моделей, полей, функций, файлов, путей, миграций, настроек и команд сохраняются без изменений; пояснение добавляется рядом и не подменяет идентификатор.

> **Простыми словами:** Crystal хранит общие сведения о пользователях и организациях в центральной базе платформы (Platform Core DB (Database — база данных) — база общего ядра с учётными записями, организациями, членством и настройками размещения), а рабочие данные каждой организации — в её собственной базе (Tenant DB (Database — база данных) — отдельная база с данными конкретной организации). Менеджер баз данных организаций (TDM (Tenant Database Manager — менеджер баз данных организаций) — Tenant Database Manager, подсистема создания, подключения, проверки, резервного копирования, восстановления и переноса баз организаций) управляет жизненным циклом этих баз. Это изолирует рабочие данные разных организаций.
>
> Целевая модель — отдельная центральная база платформы (Platform Core DB (Database — база данных) — хранилище общих данных и механизмов управления) и отдельная база данных каждой организации (Tenant DB (Database — база данных) — хранилище её рабочих данных). Документ фиксирует технические решения для реализации и безопасный путь перехода. Наличие кода менеджера баз данных организаций (TDM (Tenant Database Manager — менеджер баз данных организаций) — Tenant Database Manager, подсистема управления базами организаций), отдельных баз или автоматизированного создания инфраструктуры не предполагается до фактической реализации и проверок. Консервативные параметры реализации приведены в разделе 15; они не являются SLA (Service Level Agreement — соглашение об уровне обслуживания, фиксирующее обязательства по доступности и качеству сервиса). Ввод в промышленную эксплуатацию запрещён до подключения промышленного менеджера секретов (Secret Manager — защищённое хранилище паролей и ключей), проверки резервного копирования и восстановления, а также репетиции переноса данных.

---

## 1. Цель и границы

**Актуальная реализация на 29.12.2026:** локальный проект переведён на отдельную центральную базу Core (Core Database — база общего ядра платформы) и отдельные базы организаций Tenant DB (Tenant Database — рабочие базы конкретных организаций); см. раздел 25. Разделы 18–24 фиксируют этапы реализации 28.12.2026 и их ограничения на соответствующий момент. Они не заменяют текущие статусы единого плана.

Менеджер баз данных организаций TDM (Tenant Database Manager — подсистема создания, размещения, подключения и обслуживания баз организаций) обеспечивает хранение данных каждой организации в отдельной базе PostgreSQL (система управления реляционными базами данных) и безопасное подключение серверной части приложения Backend (компонента, обрабатывающего запросы, выполняющего бизнес-правила и обращающегося к данным) к нужной базе.

Целевая модель уже утверждена на уровне платформы:

- одна центральная база ядра платформы Platform Core DB (Core Database — хранилище глобальных учётных записей, организаций и членства);
- одна база данных Tenant DB (Tenant Database — отдельное хранилище рабочих данных) на каждую организацию;
- несколько управляемых кластеров PostgreSQL (системы управления реляционными базами данных) могут обслуживать множество баз организаций Tenant DB (Tenant Database — отдельных хранилищ данных организаций);
- отдельный сервер или экземпляр PostgreSQL (server/instance — самостоятельная установка системы управления базами данных) для каждой организации не требуется;
- приложения остаются модульным монолитом;
- взаимодействия между продуктами в разных базах организаций Tenant DB (Tenant Database — отдельная база конкретной организации) выполняются через публичные контракты и события, а не через межбазовые внешние ключи FK (Foreign Key — ограничения, связывающие записи таблиц).

Менеджер баз данных организаций TDM (Tenant Database Manager — инфраструктурная подсистема центрального ядра платформы Platform Core) не владеет бизнес-данными системы управления взаимоотношениями с клиентами CRM (Customer Relationship Management), модуля задач Tasks, складской системы WMS (Warehouse Management System) и других продуктов, а также не реализует их бизнес-операции.

### Не входит в первую реализацию

- переход к микросервисам;
- отдельный PostgreSQL cluster для каждого клиента по умолчанию;
- автоматическое горизонтальное шардирование таблиц внутри одной Tenant DB (Database — база данных);
- распределённые транзакции и двухфазная фиксация (two-phase commit — согласование одной транзакции между несколькими базами) между центральной базой Core DB (Core Database — база общего ядра) и базой организации Tenant DB (Tenant Database — отдельная рабочая база);
- автоматическое перемещение баз по нагрузке без управляемой операции;
- изменение пользовательских бизнес-сценариев системы CRM (Customer Relationship Management — управление взаимоотношениями с клиентами) и модуля Tasks (управления задачами), не требуемое разделением хранилищ.

## 2. Подтверждённое исходное состояние

### 2.1 Реализовано сейчас

- Серверная часть Backend (обработка запросов и бизнес-правил) построена как модульный монолит на FastAPI (веб-платформе Python для программных интерфейсов), SQLAlchemy Async (асинхронной библиотеке доступа к базам данных), PostgreSQL (системе управления реляционными базами данных) и Alembic (инструменте управления версиями структуры базы данных).
- `backend/app/core/database.py` предоставляет кешируемые функции `get_engine()` (создание или получение движка подключения к базе), `get_session_factory()` (получение фабрики сессий базы данных) и общий `get_db_session()` (предоставление сессии для работы с базой).
- Единственный адрес базы данных поступает из `CRYSTAL_DATABASE_URL` (настройки адреса подключения к базе); создаётся один движок Engine (объект управления подключениями) и пул соединений pool (набор повторно используемых подключений) на процесс приложения.
- `TenantContext` содержит `tenant_id`, `user_id`, `role_code`.
- `get_verified_tenant_context()` проверяет активного пользователя и Membership по общей БД после чтения `X-Tenant-ID`.
- Большинство API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) dependencies и продуктовых сервисов получают одну и ту же модель `AsyncSession`.
- `Product Registry` хранит tenant entitlement, installation и configuration в общей БД.
- Alembic использует один migration chain и один `CRYSTAL_DATABASE_URL`.
- Event Worker получает один `async_sessionmaker` и работает с общей БД.
- ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) metadata объединяет модели Identity, Product Registry, CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами), Tasks, Activities, Audit, Events и Relationships в одном `Base`.

### 2.2 Ключевое ограничение текущей реализации

Одна текущая `AsyncSession` может читать и изменять одновременно User/Membership, Product Registry и бизнес-сущности. После физического разделения это станет невозможным без изменения границ сессий и транзакций.

Нельзя заменить `get_engine()` на выбор Engine по tenant_id, оставив текущие зависимости и сервисы без изменений. Такой подход создаст неявные подключения, транзакции на неправильной базе и скрытые cross-database предположения.

## 3. Целевая логическая архитектура

```text
                         Crystal Backend
                               |
                    Authentication / API
                               |
                  Platform Core DB Session
                               |
          User -> Organization -> Active Membership
                               |
                     Verified TenantContext
                               |
                   Tenant Database Manager
                               |
                  Tenant Placement Registry
                               |
                Cluster + Database + Secret Ref
                               |
                 Tenant Engine / Session Pool
                               |
                       Tenant DB Session
                               |
       +-----------------------+-----------------------+
       |                       |                       |
      CRM                  Tasks/Projects          Other products
       |                       |                       |
       +----------- Tenant-local transaction ----------+
                               |
                      Tenant Outbox / Inbox

Platform Core DB:
- Users, Organizations, Memberships, Auth Sessions
- Platform authorization and product registry
- Tenant placement and provisioning operations
- Platform audit and Core event outbox/inbox
```

Core DB (Database — база данных) и Tenant DB (Database — база данных) имеют отдельные SQLAlchemy Engine, connection pools, metadata ownership и migration lifecycle. Они не объединяются в один ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) Session.

## 4. Владение данными и предварительная классификация

Классификация основана на утверждённой архитектуре и текущих ORM-моделях (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных). Перед физическим переносом она должна быть проверена по каждой таблице и FK (Foreign Key — внешний ключ, связывающий записи таблиц).

### 4.1 Platform Core DB (Database — база данных)

| Область | Сущности / таблицы | Причина |
|---|---|---|
| Identity | `users`, `auth_sessions` | Глобальная учётная запись и аутентификация |
| Organizations | `organizations`, `memberships` | Организация и членство пользователя |
| Platform authorization | системные роли, permissions и назначения, если они глобальны | Общая модель доступа |
| Product Registry | `tenant_product_entitlements`, `tenant_product_installations`, `tenant_product_configurations` | Управление доступностью и конфигурацией продуктов |
| Database Registry | кластеры, размещения, provisioning operations, migration status | Control plane TDM (Tenant Database Manager — менеджер баз данных организаций) |
| Platform audit | события входа, безопасности, глобальные административные действия | Аудит ядра |
| Platform events | Core Outbox/Inbox/Delivery для глобальных операций | События без бизнес-транзакции конкретной Tenant DB (Database — база данных) |
| Platform integrations | глобальные API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) clients, connection metadata и ссылки на секреты | Управление интеграциями платформы |

Секреты подключения не хранятся в таблицах открытым текстом. Core DB (Database — база данных) хранит только secret reference / идентификатор секрета в Secret Manager.

### 4.2 Tenant DB (Database — база данных)

В каждой Tenant DB (Database — база данных) находятся данные одной организации:

- CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами): Company, Contact, ContactCompanyLink, Lead, Deal, Pipeline, PipelineStage, DealParticipant, DealTransition;
- Tasks & Projects: Task, TaskParticipant и связанные сущности проектов, тегов и шаблонов;
- Activities и комментарии, принадлежащие бизнес-объектам организации;
- tenant-local audit trail бизнес-операций;
- generic relationships, tenant policies и relationship lifecycle history;
- tenant-local Outbox, Inbox, EventDelivery и попытки доставки для событий бизнес-транзакций;
- настройки и данные подключённых продуктов, если это продуктовые данные, а не платформенная конфигурация.

Каждый продукт сохраняет владение своими моделями и таблицами. Размещение в одной Tenant DB (Database — база данных) не разрешает продуктам обращаться к внутренним таблицам друг друга.

### 4.3 Сущности, требующие отдельного разрезания

**MembershipDeactivationNotice / MembershipDeactivationAssignment.** Сейчас они находятся в `identity_access.models.py`, но содержат типы бизнес-назначений Deal/Task и обрабатывают переназначение. После разделения Membership остаётся в Core DB (Database — база данных), а разбор и обработка назначений должны выполняться в каждой Tenant DB (Database — база данных) через продуктовые контракты. Core инициирует процесс событием; Tenant DB (Database — база данных) сохраняет локальный review/assignment ledger и историю. Существующие назначения не очищаются автоматически. Уведомление администратору организации строится по результатам tenant-local обработки.

**AuditLog.** Текущая таблица смешивает login/security и tenant business actions. Разделить на Platform Audit и Tenant Audit. Не пытаться выполнять единый SQL-запрос (Structured Query Language — язык запросов к реляционным базам данных) между базами; сводный аудит, если он потребуется, будет отдельным read model/проекцией.

**Outbox/Inbox.** Текущий OutboxEvent имеет FK (Foreign Key — внешний ключ, связывающий записи таблиц) на `organizations.id`, а бизнес-события записываются в транзакции CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks. Такие события должны находиться в той же Tenant DB (Database — база данных), что и бизнес-изменение; cross-database FK (Foreign Key — внешний ключ, связывающий записи таблиц) на Organization не сохраняется. `tenant_id` остаётся идентификатором в envelope, но проверяется через реестр/контекст. Для Core-операций нужен отдельный Core Outbox. Граница Inbox/Delivery определяется базой, в которой атомарно фиксируется side effect.

**Product Registry.** Каталог manifest и runtime providers остаются в коде приложения. Entitlement, installation, lifecycle и платформенная конфигурация организации находятся в Core DB (Database — база данных). Продуктовые рабочие данные и настройки, непосредственно обслуживающие бизнес-процессы, остаются в Tenant DB (Database — база данных).

**Пользовательские ссылки в бизнес-данных.** UUID (Universally Unique Identifier — универсальный уникальный идентификатор) пользователя и автора могут храниться в Tenant DB (Database — база данных) как внешние идентификаторы без FK (Foreign Key — внешний ключ, связывающий записи таблиц) на Core DB (Database — база данных). Проверка существования пользователя и активного Membership выполняется через Core-контракт. Cross-database FK (Foreign Key — внешний ключ, связывающий записи таблиц) запрещены.

## 5. Публичные контракты доступа к базам

### 5.1 Разделение сессий

Целевой Backend предоставляет разные зависимости:

- `get_core_session()` — только Platform Core DB (Database — база данных);
- `get_tenant_session(context)` — Tenant DB (Database — база данных), выбранная по проверенному TenantContext;
- `get_verified_tenant_context(core_session, identity)` — проверка User и активного Membership только через Core DB (Database — база данных);
- `get_tenant_database(tenant_id)` — внутренний resolver, недоступный HTTP-клиенту (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) напрямую.

Названия предварительные; API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) контракты фиксируются при реализации.

### 5.2 Обязательная последовательность запроса

1. Получить и проверить access token.
2. Открыть Core DB (Database — база данных) session.
3. Найти глобального User и проверить его активность.
4. Проверить Membership пользователя в запрошенной организации.
5. Сформировать серверный TenantContext.
6. По tenant_id получить активное размещение из Database Registry.
7. Проверить состояние размещения и допустимость бизнес-доступа.
8. Получить/создать tenant Engine из управляемого pool cache.
9. Открыть Tenant DB (Database — база данных) session и выполнить бизнес-операцию.
10. Закрыть обе сессии; Engine остаётся в ограниченном пуле до idle eviction или shutdown.

До успешной проверки Membership нельзя открывать соединение с Tenant DB (Database — база данных). Значения tenant_id, cluster_id, database name и connection URL (Uniform Resource Locator — адрес ресурса в сети) не принимаются от Frontend как доверенные параметры маршрутизации.

### 5.3 Транзакционные правила

- Одна SQLAlchemy AsyncSession подключена ровно к одной базе.
- Нельзя передавать Core Session в продуктовый сервис или Tenant Session в Core service.
- Нельзя рассчитывать на единый commit для Core DB (Database — база данных) и Tenant DB (Database — база данных).
- Внутри одной базы сохраняются обычные атомарные транзакции.
- Между базами применяются Outbox/Inbox, saga/process manager, idempotency key и compensating actions.
- Синхронный API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) не должен держать транзакцию Core DB (Database — база данных) открытой на время длительной операции Tenant DB (Database — база данных).

Для операций, требующих обеих баз, сначала фиксируется авторитетный переход состояния в одной базе, затем асинхронный процесс доводит вторую сторону до согласованного состояния. Статус процесса и повторная обработка должны быть наблюдаемыми.

## 6. Tenant Database Registry

Registry размещается в Platform Core DB (Database — база данных) и хранит control-plane метаданные, но не открытые credentials.

Предварительная модель:

### 6.1 DatabaseCluster

- `id`;
- `code` и display name;
- provider/type (PostgreSQL);
- endpoint reference;
- secret reference для административного и runtime доступа;
- region / availability zone;
- capacity limits: database count, connection budget;
- status: provisioning, active, draining, unavailable, retired;
- health status и timestamps.

### 6.2 TenantDatabasePlacement

- `tenant_id` — UNIQUE;
- `cluster_id`;
- database name (opaque, без email/названия организации);
- `status`: provisioning, migrating, ready, read_only, moving, restoring, unavailable, deleting, deleted;
- `placement_version` — монотонная версия для инвалидирования кэшей;
- `schema_revision`;
- `credential_secret_ref`;
- backup policy reference;
- created/updated timestamps.

На первом этапе допускается одно активное размещение на tenant. История предыдущих размещений хранится отдельно и не перезаписывается.

### 6.3 TenantDatabaseOperation

- operation_id / idempotency key;
- tenant_id и целевой placement;
- operation type: provision, migrate, backup, restore, move, validate, decommission;
- state, attempt, lease owner, lease expiry, heartbeat;
- started_at, completed_at, retry_after;
- safe error code и диагностическая ссылка без секретов;
- инициатор и audit correlation id (Identifier — идентификатор объекта или записи).

### 6.4 Правила реестра

- UNIQUE(tenant_id) для активного placement.
- Состояния меняются только через TDM (Tenant Database Manager — менеджер баз данных организаций) application service.
- Секреты хранятся в Secret Manager; в БД — только ссылки.
- Изменение placement увеличивает placement_version.
- Удалённое/неактивное размещение не выбирается для новых сессий.
- Ошибки registry трактуются fail-closed: запрос не переключается на произвольную или предыдущую базу.

## 7. Engine и connection pool manager

TDM (Tenant Database Manager — менеджер баз данных организаций) управляет Engine/sessionmaker отдельно для каждого активного placement.

### 7.1 Ключ кэша

Минимальный ключ: `(tenant_id, placement_version, credential_version)`. Нельзя использовать только tenant_id: после переноса или ротации credentials старый Engine должен быть инвалидирован.

### 7.2 Требования к кэшу

- ограничение максимального числа Engine на процесс;
- idle TTL (Time To Live — срок действия или хранения значения) и LRU (Least Recently Used — алгоритм вытеснения давно не использовавшегося элемента) eviction;
- закрытие Engine через `await engine.dispose()`;
- защита от одновременного создания нескольких Engine для одного ключа;
- bounded pool_size и max_overflow;
- отдельный глобальный лимит соединений процесса и бюджета кластера;
- connection timeout, pool timeout, pre-ping;
- метрики pool checkout/overflow/wait/timeout;
- принудительная инвалидизация по placement_version;
- корректное закрытие всех пулов при shutdown.

Нельзя создавать неограниченный `lru_cache` по tenant_id и оставлять Engine навсегда. Нельзя держать постоянный пул для каждой организации, если количество организаций может превышать бюджет PostgreSQL.

### 7.3 Масштабирование

Пулы локальны для процесса Backend. При нескольких API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/worker процессах суммарный бюджет соединений умножается на число процессов. Поэтому лимиты задаются с учётом deployment topology и PostgreSQL/PgBouncer. PgBouncer рассматривается как инфраструктурный оптимизатор, а не как замена tenant routing и session lifecycle.

## 8. Provisioning организации

Создание Organization в Core DB (Database — база данных) не должно синхронно создавать базу и выполнять все миграции в HTTP-транзакции (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером).

Предлагаемый процесс:

```text
REQUESTED
   -> ALLOCATING
   -> DATABASE_CREATED
   -> MIGRATING
   -> SEEDING
   -> VALIDATING
   -> READY
   -> FAILED_RETRYABLE / FAILED_FINAL
```

1. В Core DB (Database — база данных) создаются Organization, Membership владельца, placement intent и Provisioning Operation.
2. Core Outbox фиксирует `tenant.database.provision_requested` в той же Core-транзакции.
3. Provisioning worker выбирает кластер по capacity/policy и создаёт database с безопасным именем.
4. Создаёт runtime credential с минимальными правами и сохраняет secret reference.
5. Применяет Platform Tenant Base schema и обязательные migrations.
6. Применяет migrations подключаемых по умолчанию продуктов согласно их manifests.
7. Создаёт минимальные системные настройки и начальные записи Tenant DB (Database — база данных).
8. Проверяет revision, обязательные таблицы, tenant identity marker и подключение runtime role.
9. Переводит placement и provisioning operation в READY.
10. Core API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) сообщает, что организация готова к работе.

### Идемпотентность и сбои

- Каждый шаг имеет operation_id и идемпотентен.
- Повторная доставка provisioning event не создаёт вторую базу.
- Worker использует lease/heartbeat и повторные попытки с backoff.
- Ошибка миграции не переводит базу в READY.
- Частично созданная база сохраняется для безопасного retry/diagnostics; автоматическое удаление разрешено только по явной compensating policy.
- Организация остаётся в состоянии provisioning и не получает доступ к бизнес-API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) до READY.
- Ручной retry и безопасное возобновление операции доступны администраторам платформы.

## 9. Миграции и версии схемы

Нужны два независимых migration domains:

1. **Core Alembic chain** — схема Platform Core DB (Database — база данных).
2. **Tenant Alembic chain** — общая tenant base schema и продуктовые миграции.

### 9.1 Tenant migration manifest

Каждый продукт публикует декларативные migration metadata: продукт, версия схемы, минимальная Platform API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) version, dependencies, revision range и checksum. Выполняемый migration code остаётся trusted code, поставляемым вместе с приложением. Внешний произвольный код не загружается.

### 9.2 Выполнение

- Миграции выполняются deployment/provisioning orchestrator, не в пользовательском запросе.
- Для каждой Tenant DB (Database — база данных) используется advisory lock и отдельная connection с NullPool для migration runner.
- Сохраняются текущая revision, целевая revision, checksum, start/end, результат и safe error.
- Повторное выполнение проверяет revision и checksum; неизвестное состояние блокирует дальнейшее обновление.
- Порядок: tenant base → зависимости → миграции активных/устанавливаемых продуктов.
- Rollback не считается универсальной стратегией; destructive downgrade не запускается автоматически.
- Новая версия приложения должна поддерживать период совместимости схемы на время rolling deployment.

## 10. Outbox, Inbox и межбазовые процессы

### 10.1 Локальные события

Бизнес-событие CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks записывается в Outbox той же Tenant DB (Database — база данных) и той же транзакцией, что и бизнес-изменение. Core-событие (регистрация организации, provisioning, изменение Membership, изменение placement) записывается в Core Outbox в Core-транзакции.

### 10.2 Доставка

- Worker получает перечень активных размещений через Core Registry.
- Он не держит один глобальный DB (Database — база данных) session на всё выполнение.
- Для каждого tenant открывает ограниченную Tenant DB (Database — база данных) session только на время конкретного batch.
- Polling всех Tenant DB (Database — база данных) по частому общему циклу не должен становиться постоянным решением при большом числе tenants. Предусмотреть scheduler/shard queue и справедливое распределение polling.
- Cross-database consumer использует Inbox в базе-получателе и idempotent handler.
- Если source delivery ACK и target inbox commit не могут быть атомарными, допускается повторная доставка; повтор должен безопасно завершаться как duplicate.
- Core и Tenant event envelopes сохраняют event_id, tenant_id, event_type, schema_version, occurred_at, producer, correlation_id и causation_id.

### 10.3 Membership lifecycle

Деактивация Membership фиксируется в Core DB (Database — база данных) и публикует событие. Tenant worker для соответствующей организации обрабатывает назначения в Deal/Task и других продуктах через их публичные contracts. Старые назначения остаются на месте. Tenant-local assignment review хранит перечень найденных назначений и результат ручной обработки. Core показывает статус обработки и направляет уведомление руководителю/ответственному администратору.

Поскольку организация имеет одну Tenant DB (Database — база данных), fan-out по продуктам выполняется внутри этой базы, но через публичные application contracts, а не прямым чтением чужих таблиц.

## 11. Backup, restore и tenant move

### 11.1 Backup

- Политика backup назначается каждой Tenant DB (Database — база данных) и Core DB (Database — база данных) отдельно.
- Используются PostgreSQL-native backups и WAL/PITR на уровне кластера.
- Метаданные backup, checksum, timestamp, retention и restore test result фиксируются в Registry/operation ledger.
- Backup считается пригодным только после проверки целостности и периодического restore drill.
- Удаление организации не означает немедленное удаление её backup: применяется согласованная retention/legal hold policy.

### 11.2 Restore

- Restore выполняется в изолированное целевое размещение.
- Проверяются schema revision, tenant identity marker, row counts/consistency checks и доступность runtime role.
- Переключение Registry на восстановленную базу выполняется только после validation.
- Старое размещение остаётся read-only/retained до завершения контрольного периода.

### 11.3 Перенос между кластерами

Перенос — управляемая операция, а не простая замена connection string:

1. резервирование target placement;
2. создание target DB (Database — база данных) и применение совместимой схемы;
3. initial copy / snapshot;
4. синхронизация изменений через PostgreSQL logical replication или контролируемый change log;
5. короткая фаза read-only/freeze writes;
6. проверка lag и consistency;
7. атомарное обновление placement_version и active placement в Core Registry;
8. инвалидирование старых pools во всех процессах;
9. smoke tests на новом размещении;
10. удержание source DB (Database — база данных) для rollback window, затем архивирование по policy.

До утверждения RPO (Recovery Point Objective — целевая точка восстановления данных)/RTO (Recovery Time Objective — целевое время восстановления) и доступности logical replication нельзя обещать zero-downtime move.

## 12. Переход от текущей общей БД

Миграция должна быть поэтапной и обратимой настолько, насколько это практически возможно.

### Фаза A — подготовка control plane

- инвентаризация всех таблиц, FK (Foreign Key — внешний ключ, связывающий записи таблиц), unique constraints, indexes, triggers, views и SQL (Structured Query Language — язык запросов к реляционным базам данных) statements;
- окончательная матрица Core/Tenant ownership;
- отдельные Core/Tenant metadata и Alembic chains;
- Registry и TDM (Tenant Database Manager — менеджер баз данных организаций) contracts;
- Core/Tenant sessions без переключения production traffic;
- тестовый provisioning на `crystal_crm_test`.

### Фаза B — совместимость приложения

- разделение Core и Tenant dependencies;
- перенос Core-only операций на Core session;
- перенос бизнес-операций на Tenant session;
- устранение cross-database ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) joins/FKs;
- замена прямого использования `get_session_factory()` на явные Core/Tenant factories;
- адаптация worker, audit, event consumers и membership lifecycle;
- регрессионные тесты tenant isolation.

### Фаза C — перенос данных

- экспорт Core таблиц и tenant-owned данных из legacy DB (Database — база данных);
- перенос Core сущностей в Core DB (Database — база данных);
- разбиение бизнес-таблиц по tenant_id в соответствующие Tenant DB (Database — база данных);
- сохранение UUID (Universally Unique Identifier — универсальный уникальный идентификатор) и исторических timestamps;
- преобразование cross-database FK (Foreign Key — внешний ключ, связывающий записи таблиц) в проверяемые UUID (Universally Unique Identifier — универсальный уникальный идентификатор) references;
- перенос/разделение audit и event streams;
- сверка количества строк, orphan references, уникальности и бизнес-инвариантов.

Для первого production cutover предпочтителен контролируемый maintenance window с запретом записи, финальным delta copy, проверками и переключением registry. Dual-write в две базы не использовать как default: он создаёт частичные записи и требует полноценного reconciliation protocol. Если downtime станет неприемлемым, online migration проектируется отдельным решением с CDC/replication и формальными гарантиями.

### Фаза D — включение маршрутизации

- включение Tenant DB (Database — база данных) routing для ограниченной тестовой организации;
- проверка авторизации, чтения/записи, событий, файлов и фоновых задач;
- постепенное подключение остальных тестовых tenants;
- production rollout только после согласованного cutover plan и backup/restore drill.

### Фаза E — завершение legacy

- запрет записи в legacy tenant tables;
- сохранение legacy DB (Database — база данных) read-only на согласованный срок;
- сверка отчётов и исторических данных;
- удаление legacy schema только после отдельного разрешения и завершения retention period.

## 13. Безопасность и отказоустойчивость

- Маршрутизация только по серверному verified TenantContext.
- Fail closed при отсутствии Registry mapping, неизвестном состоянии placement или недоступном Secret Manager.
- Runtime DB (Database — база данных) role не имеет CREATE DATABASE, SUPERUSER и прав миграционного владельца.
- Provisioning/migration role отделена от runtime role.
- Секреты не попадают в логи, traces, exceptions, audit details и ответы API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами).
- Tenant database name и connection URL (Uniform Resource Locator — адрес ресурса в сети) не раскрываются клиенту.
- Pool key включает placement/credential version; stale pool не может продолжать работу после подтверждённого cutover.
- Таймауты ограничивают ожидание соединения; retry не повторяет неидемпотентную бизнес-операцию без idempotency key.
- Backup encryption, TLS (Transport Layer Security — протокол защиты сетевого соединения), rotation и доступы к secret store обязательны.
- Health/readiness разделяют состояние Core DB (Database — база данных), конкретной Tenant DB (Database — база данных) и общий статус приложения.
- Недоступность одной Tenant DB (Database — база данных) не должна останавливать запросы к другим организациям и Core API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами).
- Не использовать общий fallback на legacy DB (Database — база данных) при ошибке tenant routing.

## 14. Тестовая стратегия и критерии готовности

### Unit

- placement resolver: ready/not-ready/missing/moving/restore states;
- pool cache: reuse, concurrency, LRU (Least Recently Used — алгоритм вытеснения давно не использовавшегося элемента)/TTL (Time To Live — срок действия или хранения значения) eviction, version invalidation, dispose;
- secret resolution без утечки значений;
- provisioning state transitions, retry и idempotency;
- migration manifest compatibility и checksum validation.

### Integration

- две Tenant DB (Database — база данных) на одном PostgreSQL cluster;
- Core DB (Database — база данных) + две Tenant DB (Database — база данных) с разными tenants;
- один пользователь состоит в нескольких организациях;
- tenant A не может получить данные tenant B через подмену header, ID (Identifier — идентификатор объекта или записи) или cache key;
- проверка, что до Membership verification tenant pool не создаётся/не используется;
- Core Session не выполняет запросы к Tenant metadata и наоборот;
- product migrations запускаются только на нужной Tenant DB (Database — база данных);
- Outbox/Inbox и worker работают на нескольких tenants;
- отказ одной Tenant DB (Database — база данных) не блокирует другую;
- перенос меняет placement_version и закрывает старый pool;
- restore не публикуется до завершения validation;
- Membership deactivation сохраняет старые назначения и требует ручной обработки.

### Operational

- connection budget соблюдается при заданном числе API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/worker процессов;
- provisioning можно повторить после сбоя на каждом шаге;
- backup restore drill проходит на отдельной базе;
- tenant move имеет проверяемые source/target checksums и rollback procedure;
- все операции TDM (Tenant Database Manager — менеджер баз данных организаций) имеют audit trail и correlation id (Identifier — идентификатор объекта или записи).

### Критерии готовности TDM (Tenant Database Manager — менеджер баз данных организаций) v1

1. Core DB (Database — база данных) и Tenant DB (Database — база данных) имеют независимые migration chains.
2. Registry однозначно и безопасно определяет active placement.
3. Все API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) получают Core/Tenant sessions явно и по назначению.
4. Нет неявных cross-database ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) joins, FK (Foreign Key — внешний ключ, связывающий записи таблиц) или shared session.
5. Pool manager ограничивает ресурсы и корректно инвалидирует Engine.
6. Provisioning идемпотентен, наблюдаем и восстанавливается после сбоев.
7. Worker и события поддерживают множество Tenant DB (Database — база данных).
8. Backup/restore и перенос проверены на тестовом контуре.
9. Существующие tenant isolation, RBAC (Role-Based Access Control — управление доступом на основе назначенных ролей), Membership и продуктовые тесты проходят.
10. Данные не теряются, а назначения и история Membership сохраняют утверждённую семантику.

## 15. Зафиксированные технические defaults реализации v0.2

Архитектурное направление и начальные эксплуатационные defaults определены. Значения ниже обеспечивают безопасную реализацию, но не являются обещанием производительности или SLA (Service Level Agreement — соглашение об уровне обслуживания).

### 15.1 Secret Manager

- В Backend вводится интерфейс `SecretProvider`; бизнес-код и TDM (Tenant Database Manager — менеджер баз данных организаций) не читают секреты напрямую из таблиц.
- Для local/test допускается `EnvironmentSecretProvider`, разрешающий `secret_ref` в переменную окружения.
- Production-провайдер должен быть подключён к управляемому Secret Manager (Vault или cloud-native secret store). Пока он не настроен, production tenant routing и provisioning должны завершаться fail-closed.
- В Database Registry хранятся только `secret_ref`, credential version и служебные метаданные; connection URL (Uniform Resource Locator — адрес ресурса в сети), пароль и ключи не сохраняются в открытом виде.

### 15.2 PostgreSQL placement

- Начальное размещение: один управляемый PostgreSQL cluster; модель Registry сразу поддерживает несколько clusters.
- На организацию создаётся отдельная database, а не отдельный PostgreSQL server.
- Имена database генерируются непрозрачно и не содержат email, slug или название организации.
- Runtime role не имеет SUPERUSER, CREATEDB и прав миграционного владельца. Provisioning/migration role отделена от runtime role.

### 15.3 Connection budget

Консервативные стартовые defaults на один Backend-процесс:

- `max_cached_tenant_engines = 8`;
- `pool_size = 1`, `max_overflow = 1`;
- `pool_timeout = 5s`, `pool_recycle = 1800s`, `pool_pre_ping = true`;
- `idle_ttl = 300s`, LRU (Least Recently Used — алгоритм вытеснения давно не использовавшегося элемента) eviction и обязательный `engine.dispose()`;
- Core DB (Database — база данных) pool: `pool_size = 5`, `max_overflow = 5`.

Все значения конфигурируемы. Суммарный бюджет рассчитывается с учётом количества API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/worker процессов и лимита PostgreSQL/PgBouncer. Pool cache без верхнего предела запрещён.

### 15.4 Backup, restore и удаление

- Backup policy Core DB (Database — база данных) и каждой Tenant DB (Database — база данных) независимы.
- Для начального эксплуатационного профиля целевой retention backup — 7 дней после фактического внедрения backup worker и проверки restore drill.
- RPO (Recovery Point Objective — целевая точка восстановления данных)/RTO (Recovery Time Objective — целевое время восстановления) не объявляются и не гарантируются до автоматизации backup, проверки PITR и регулярных restore drills.
- Удаление организации переводит placement в quarantine/deleting; физическое удаление базы и backup не выполняется автоматически. Purge требует отдельной retention/legal-hold policy и явной административной операции.

### 15.5 Cutover и tenant move

- Первый перенос из legacy DB (Database — база данных) выполняется в maintenance window с запретом записи, финальным delta copy, reconciliation и проверкой restore.
- Dual-write в legacy и новые базы не используется.
- Zero-downtime/near-zero-downtime для первого cutover не обещается.
- Tenant move между clusters не входит в первоначальный runtime rollout; контракт операции и `placement_version` предусматриваются заранее, выполнение включается после отдельного rehearsal.

### 15.6 Владение данными и события

- Platform Core DB (Database — база данных): Users, Organizations, Memberships, Auth Sessions, Product Registry control plane, Database Registry, Platform Audit и Core Outbox/Inbox.
- Tenant DB (Database — база данных): CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks/WMS (Warehouse Management System — система управления складом) data, tenant relationships/policies, бизнес-аудит и Tenant Outbox/Inbox/Delivery.
- Tenant-owned user references остаются UUID (Universally Unique Identifier — универсальный уникальный идентификатор) без cross-database FK (Foreign Key — внешний ключ, связывающий записи таблиц); проверка активности пользователя и Membership выполняется через Core contracts.
- Деактивация Membership фиксируется в Core и инициирует событие. Обработка Deal/Task assignments выполняется в соответствующей Tenant DB (Database — база данных); назначения автоматически не очищаются, ручная обработка сохраняется.
- Worker получает active placements через Core Registry и обрабатывает tenants ограниченными batch-сессиями; отказ одной Tenant DB (Database — база данных) не блокирует остальные.

### 15.7 Production gate

Production routing/cutover не включается, пока не выполнены все условия: production SecretProvider подключён; Core/Tenant migration chains независимы; runtime credentials ограничены; backup/restore drill пройден; миграция legacy данных сверена; tenant isolation и отказ одной Tenant DB (Database — база данных) проверены; worker и membership lifecycle работают через межбазовые Outbox/Inbox.

## 16. Graphify baseline и подтверждённые точки влияния

На момент анализа Graphify snapshot: `3d0536dd6c6bf21cf9f65c7a5d83f87549d3c03e`, freshness около одного часа. Snapshot не гарантированно включает последние незакоммиченные изменения; Graphify использован для навигации по индексированной архитектуре, а ключевые выводы сверены чтением локальных файлов.

Graphify показал:

- `get_engine()` / `get_session_factory()` — центральные database factories, связанные с API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), lifespan, worker и большим числом тестов;
- `TenantContext` — общий контракт, используемый большим числом API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) endpoints и сервисов;
- `get_verified_tenant_context()` проверяет Membership через текущую общую сессию;
- `run_worker()` получает одну session factory и выполняет Event/Retention операции в одном DB (Database — база данных) scope;
- `Base` объединяет 34 ORM-модели (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) из Platform, CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами), Tasks и инфраструктурных модулей;
- Product Registry операции блокируют и изменяют tenant installations в текущей общей базе;
- Alembic `env.py` строит engine из одного `CRYSTAL_DATABASE_URL`;
- membership deactivation сейчас напрямую читает Deal/Task и пишет notice/assignments в той же транзакции.

Graphify caller census неполон и помечен `partial`; его списки связей не являются доказательством полного охвата. Поэтому до реализации потребуется обновить индекс и дополнить анализ поиском прямых `get_session_factory()`, `get_db_session()`, `session.commit()`, raw SQL (Structured Query Language — язык запросов к реляционным базам данных) и FK (Foreign Key — внешний ключ, связывающий записи таблиц) по всей разрешённой области Backend (без `node_modules` и без анализа Vite).

## 17. Предлагаемая последовательность проектирования и реализации

1. **TDM (Tenant Database Manager — менеджер баз данных организаций)-0 — зафиксировать implementation baseline:** ownership, cross-db (Database — база данных) events, audit, Membership lifecycle и консервативные технические defaults описаны в версии v0.2.
2. **TDM (Tenant Database Manager — менеджер баз данных организаций)-1 — Core/Tenant metadata:** разделить ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) metadata и независимые migration domains; без переноса production данных.
3. **TDM (Tenant Database Manager — менеджер баз данных организаций)-2 — Registry и pool manager:** cluster/placement registry, secret references, bounded Engine cache и тесты.
4. **TDM (Tenant Database Manager — менеджер баз данных организаций)-3 — Session boundaries:** Core/Tenant dependencies, TenantContext routing, постепенное разделение API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и сервисов.
5. **TDM (Tenant Database Manager — менеджер баз данных организаций)-4 — Provisioning и migrations:** idempotent worker, tenant schema lifecycle, product migration manifests.
6. **TDM (Tenant Database Manager — менеджер баз данных организаций)-5 — Events и background jobs:** Core/Tenant Outbox, worker scheduling, cross-database Inbox и membership workflow.
7. **TDM (Tenant Database Manager — менеджер баз данных организаций)-6 — Data migration rehearsal:** копирование в тестовый контур, reconciliation и проверка восстановления.
8. **TDM (Tenant Database Manager — менеджер баз данных организаций)-7 — Cutover readiness:** backup/restore drills, tenant move rehearsal, нагрузочные и security tests, план переключения.

Каждый этап завершается отдельным отчётом и не подразумевает автоматического применения миграций к основной БД. Тестовые миграции и проверки выполняются только на `crystal_crm_test` или отдельной временной тестовой базе. Применение миграций к любой постоянной базе требует отдельного разрешения.


## 18. Реализация TDM (Tenant Database Manager — менеджер баз данных организаций)-1 — фактическое состояние на 28.12.2026

Подготовительный этап разделения ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) metadata и migration domains выполнен в исходном коде:

- `CoreBase` содержит глобальные модели `Organization`, `User`, `AuthSession` и `Membership`.
- `TenantBase` содержит tenant-owned CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks/WMS (Warehouse Management System — система управления складом), tenant Product Registry state, Relationship Service, tenant AuditLog/Outbox/Inbox и записи Membership deactivation workflow.
- `TenantEntityMixin.tenant_id` и ссылки tenant-моделей на Core users/organizations/memberships представлены UUID (Universally Unique Identifier — универсальный уникальный идентификатор) без межбазовых FK (Foreign Key — внешний ключ, связывающий записи таблиц). Внутри Tenant DB (Database — база данных) сохранены FK (Foreign Key — внешний ключ, связывающий записи таблиц) между локальными бизнес-сущностями, event delivery и deactivation notice/assignment.
- `app/db/metadata.py` — единая точка импорта моделей для Alembic metadata domains.
- Core migrations: `alembic-core.ini`, `migrations_core/env.py`, `migrations_core/versions/`; единственный разрешённый URL (Uniform Resource Locator — адрес ресурса в сети) — `CRYSTAL_CORE_DATABASE_URL`.
- Tenant migrations: `alembic-tenant.ini`, `migrations_tenant/env.py`, `migrations_tenant/versions/`; единственный разрешённый URL (Uniform Resource Locator — адрес ресурса в сети) — `CRYSTAL_TENANT_DATABASE_URL`.
- Оба новых migration env fail-closed и не используют fallback на `CRYSTAL_DATABASE_URL`. Таблицы версии Alembic имеют независимые имена.
- Прежняя `migrations/` chain остаётся legacy-контуром для существующей общей БД. Autogenerate в ней отключён, чтобы новое раздельное ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) metadata не предложило удалить legacy cross-database FK (Foreign Key — внешний ключ, связывающий записи таблиц) до отдельного cutover.

**Границы готовности:** Core baseline revision `core_0001` создана на TDM (Tenant Database Manager — менеджер баз данных организаций)-4, но не применялась. Tenant baseline revision и Core Outbox ещё не созданы. До включения `CRYSTAL_CORE_DATABASE_URL` текущее приложение продолжает работать через legacy `CRYSTAL_DATABASE_URL`. Никакие миграции и подключения к БД не запускались, данные не перемещались.


## 19. Реализация TDM (Tenant Database Manager — менеджер баз данных организаций)-2 — Registry, SecretProvider и Tenant Engine pool

В Platform Core добавлен первый runtime-слой управления размещением Tenant DB (Database — база данных):

- `DatabaseCluster` хранит непубличные параметры PostgreSQL cluster: host, port, SSL (Secure Sockets Layer — устаревший протокол защиты сетевого соединения) mode и активность. Пароли и connection URLs в таблицу не записываются.
- `TenantDatabasePlacement` связывает Organization с cluster и opaque database name; хранит только `secret_ref`, `credential_version`, `placement_version` и lifecycle status. В Core Registry разрешено только одно текущее placement на tenant.
- `get_ready_tenant_placement()` возвращает размещение только при статусе `ready` и активном cluster; отсутствие готового размещения приводит к fail-closed ошибке.
- `SecretProvider` — асинхронный порт. `EnvironmentSecretProvider` разрешён только в local/test, читает JSON (JavaScript Object Notation — формат обмена структурированными данными) credentials по валидированному имени переменной окружения и запрещён в staging/production. Production требует отдельный managed Secret Manager adapter.
- `build_tenant_database_url()` строит SQLAlchemy URL (Uniform Resource Locator — адрес ресурса в сети) из cluster, placement и credentials; пароль не сохраняется в Registry и скрывается из repr.
- `TenantDatabaseResolver` читает placement через Core session, освобождает Core connection до обращения к SecretProvider и возвращает tenant session factory только после проверки совпадения TenantContext и placement.
- `TenantEnginePoolManager` реализует bounded LRU (Least Recently Used — алгоритм вытеснения давно не использовавшегося элемента)/TTL (Time To Live — срок действия или хранения значения) cache: defaults 8 engines на процесс, `pool_size=1`, `max_overflow=1`, timeout 5s, recycle 1800s, idle TTL (Time To Live — срок действия или хранения значения) 300s, `pool_pre_ping`. Ключ включает tenant, cluster, database и placement/credential versions; смена версии инвалидирует старый pool. Предусмотрены `evict_idle`, `invalidate_tenant` и `dispose`.
- Добавлены отдельные `get_core_engine()` и `get_core_session_factory()` с `CRYSTAL_CORE_DATABASE_URL` и Core pool 5+5.
- В `Settings` добавлены конфигурируемые лимиты Tenant Engine pool.
- Добавлены unit tests для secret provider, URL (Uniform Resource Locator — адрес ресурса в сети) masking, повторного использования/инвалидации pool и несовпадающего TenantContext.

**Ограничения этапа:** Resolver подключён к FastAPI lifespan и Tenant session dependency в рамках TDM (Tenant Database Manager — менеджер баз данных организаций)-3; Event Worker ещё работает только с legacy session factory и не допускается к запуску при включённом Core routing. Core baseline `core_0001` создана, но не применялась; Tenant baseline отсутствует. Production SecretProvider отсутствует. Tenant DB (Database — база данных) provisioning worker добавлен в TDM (Tenant Database Manager — менеджер баз данных организаций)-4, но заблокирован до Tenant baseline. Тесты не запускались, Core/Tenant DB (Database — база данных) не подключались, никакие миграции не применялись.


## 20. Реализация TDM (Tenant Database Manager — менеджер баз данных организаций)-3 — разделение API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и транзакций Core/Tenant

### 20.1. Runtime session boundaries

В \`backend/app/core/database.py\` добавлены независимые \`get_core_engine()\` и \`get_core_session_factory()\` с отдельным pool для Platform Core. \`get_core_db_session()\` открывает Core \`AsyncSession\`; legacy \`get_db_session()\` сохранён только для совместимости до завершения cutover.

В \`backend/app/platform_core/database_registry/runtime.py\` собрана композиция Tenant Database Resolver. \`app/main.py\` создаёт resolver в lifespan только при наличии \`CRYSTAL_CORE_DATABASE_URL\`; он хранится в \`app.state.tenant_database_resolver\` и освобождает Engine pool при завершении приложения.

\`CRYSTAL_CORE_DATABASE_URL\` включает отдельную маршрутизацию. При отсутствии Core URL (Uniform Resource Locator — адрес ресурса в сети) действует только явный legacy-режим: Core session factory временно использует \`CRYSTAL_DATABASE_URL\`, а Tenant dependency открывает legacy session. При включённом Core URL (Uniform Resource Locator — адрес ресурса в сети) отсутствие resolver или ready placement приводит к HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) 503; автоматического fallback на общую БД нет.

### 20.2. Порядок API-запроса (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)

Новые dependencies в \`backend/app/api/v1/deps.py\` разделяют операции:

1. \`get_core_current_user()\` проверяет access token и загружает User через короткую Core-сессию. ORM-объект (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) отсоединяется; соединение освобождается до следующего этапа.
2. \`get_core_verified_tenant_context()\` отдельной короткой Core-сессией проверяет активные Membership и Organization, формирует \`TenantContext\` и освобождает Core connection.
3. \`get_tenant_db_session()\` по подтверждённому TenantContext получает factory через resolver и открывает отдельную Tenant-сессию.
4. \`require_core_permission()\` проверяет permission по роли из Core context.
5. \`require_core_product()\` проверяет состояние продукта в Tenant DB (Database — база данных) через ту же Tenant-сессию, которую получает endpoint.

Core-сессия не удерживается во время Tenant-запросов. Core и Tenant \`AsyncSession\` не переиспользуются между собой. Tenant dependency откатывает транзакцию при исключении; commit остаётся ответственностью application/service операции. Распределённая атомарная транзакция между двумя БД не имитируется.

### 20.3. Переведённые API-контуры (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)

На Core verification + Tenant session переведены endpoints:

- CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами): Activities, Companies, Contacts, Deals, Leads, Pipelines.
- Tasks и Task Templates.
- Warehouse.
- Relationships.
- Tenant Product Registry operations.
- Tenant Audit API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами).

Auth API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) использует Core session для login, refresh, logout, \`/me\`, profile, avatar и presence. Для legacy-режима сохранён Tenant Audit recorder; при отдельном Core URL (Uniform Resource Locator — адрес ресурса в сети) используется \`PlatformIdentityAuditRecorder\`.

Organization read endpoints (members, member avatar, current organization) работают через Core session. Registration и Membership deactivation пока не переводятся на split runtime: их текущая реализация затрагивает Core Identity и Tenant-local provisioning/assignment данные в одной сессии. Для них добавлен \`get_legacy_db_session()\`, который возвращает HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) 503 при включённом Core URL (Uniform Resource Locator — адрес ресурса в сети), чтобы не выполнять частичную запись в legacy DB (Database — база данных).

### 20.4. Core Identity contracts для Tenant-сервисов

В \`backend/app/platform_core/identity/directory.py\` добавлены короткоживущие Core contracts:
- \`get_user_names()\` / \`get_user_name()\` — пакетное получение отображаемых имён без JOIN из Tenant DB (Database — база данных), с обязательной привязкой к Membership текущего tenant (включая деактивированные членства для исторических назначений);
- \`ensure_active_members()\` / \`ensure_active_member()\` — проверка активного Membership и User через Core DB (Database — база данных).

Deals, Tasks и Activities больше не используют Core \`User\` в Tenant SQL (Structured Query Language — язык запросов к реляционным базам данных) JOIN. Проверка назначаемых участников выполняется отдельной Core-сессией. Сортировка задач по owner/creator name сохраняется через полученный Core список имён и локальный CASE по UUID (Universally Unique Identifier — универсальный уникальный идентификатор). \`TenantContext.user_name\` используется для snapshot имени автора перехода сделки.

\`MembershipDeactivationNotice\` и \`MembershipDeactivationAssignment\` остаются tenant-owned. Их текущий lifecycle service пока использует Core Membership вместе с Tenant данными и поэтому недоступен при включённом Core URL (Uniform Resource Locator — адрес ресурса в сети); его перевод требует отдельного cross-DB (Database — база данных) workflow с Core Outbox.

### 20.5. Audit и lifecycle gates

Добавлена Core ORM-модель (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) \`PlatformAuditLog\` (\`backend/app/platform_core/audit/models.py\`) и \`PlatformIdentityAuditRecorder\`; модель включена в \`app/db/metadata.py\`. На TDM (Tenant Database Manager — менеджер баз данных организаций)-4 создана Core baseline revision \`core_0001\`, включающая Platform Audit; она ещё не применялась.

Event Worker пока использует legacy session factory. \`app/main.py\` запрещает запуск приложения с Core routing, пока \`event_worker_enabled=true\`; worker routing относится к следующему этапу. Production SecretProvider adapter реализован как VaultSecretProvider: текущий \`EnvironmentSecretProvider\` разрешён только в local/test, а production resolver использует VaultSecretProvider при наличии настроек Vault.

### 20.6. Текущий статус и ограничения

- API-код (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) разделён на Core identity/authorization reads и Tenant business transactions; legacy dependencies оставлены только как compatibility path.
- \`CRYSTAL_CORE_DATABASE_URL\` нельзя включать до применения Core baseline, создания и применения Tenant baseline, заполнения Database Registry placements и настройки production SecretProvider.
- Registration, Membership deactivation и Event Worker остаются отдельными незавершёнными cross-DB (Database — база данных) workflows.
- Никакие БД не подключались, миграции не запускались, данные не перемещались.
- Тестовый fixture `backend/tests/conftest.py` принудительно очищает `CRYSTAL_CORE_DATABASE_URL`, остаётся на изолированной `crystal_crm_test` и закрывает оба Engine pool. Тесты, линтеры, type checks, Python-команды и сборки не запускались по действующему ограничению на процессы.
- Graphify использован для поиска зависимостей Core User/Membership в Tenant services. Его индекс соответствует commit \`449f932fa1a7e8b8088109eef2f73903aeadf84c\` и не отражает текущие локальные правки; после изменений локальные исходники проверены чтением. Reindex/commit не выполнялся.

TDM (Tenant Database Manager — менеджер баз данных организаций)-3 остаётся \`[~]\` до миграций, интеграционных проверок и перевода registration, membership lifecycle и worker на согласованные межбазовые workflows.

## 21. Реализация TDM (Tenant Database Manager — менеджер баз данных организаций)-4 — provisioning и migration orchestration

### 21.1. Core baseline

Создана первая Core baseline revision:

- migrations_core/versions/0001_platform_core_baseline.py;
- revision ID (Identifier — идентификатор объекта или записи): core_0001;
- независимая таблица состояния Alembic: alembic_version_core;
- включены Identity (organizations, users, auth_sessions, memberships), Database Registry (database_clusters, tenant_database_placements), Platform Audit (platform_audit_log) и durable TDM (Tenant Database Manager — менеджер баз данных организаций) operation ledger (tenant_database_operations).

Baseline является отдельной миграцией для пустой Core DB (Database — база данных). Она не применялась и не предназначена для запуска на legacy crystal_crm.

### 21.2. Durable TDM (Tenant Database Manager — менеджер баз данных организаций) operations

В app/platform_core/database_registry/models.py добавлена Core-модель TenantDatabaseOperation. В ней хранятся idempotency key, tenant/placement, тип операции, JSON (JavaScript Object Notation — формат обмена структурированными данными) payload/result, attempts, lease owner/expiry, retry schedule, correlation ID (Identifier — идентификатор объекта или записи) и безопасный error code/message.

app/platform_core/database_registry/operations.py реализует:
- идемпотентную постановку операции с проверкой повторного ключа;
- конкурентный claim через FOR UPDATE SKIP LOCKED;
- повторное получение просроченной lease;
- heartbeat;
- success/failure transitions;
- exponential backoff и немедленный terminal failure для non-retryable ошибок.

Операционные записи не содержат connection URL (Uniform Resource Locator — адрес ресурса в сети) или credentials.

### 21.3. Tenant provisioning worker

Добавлены provisioner.py и worker.py, composition root — database_registry/runtime.py.

Worker:
- запускается только при CRYSTAL_TDM_WORKER_ENABLED=true;
- требует CRYSTAL_CORE_DATABASE_URL и доступную Core schema;
- поддерживает provisioning и продуктовые `migrate` operations; остальные operation types пока не обрабатываются;
- claim-ит операции в Core DB (Database — база данных), обрабатывает их вне Core-транзакции и фиксирует результат отдельной Core-транзакцией;
- использует lease heartbeat, безопасные ошибки и retry/backoff;
- выключен по умолчанию; staging/production используют VaultSecretProvider через существующий SecretProvider contract и fail-closed конфигурацию Vault.

### 21.4. Provisioning security и tenant identity marker

DatabaseCluster теперь хранит provisioning_secret_ref; TenantDatabasePlacement — отдельный migration_secret_ref и существующий runtime secret_ref.

Provisioner требует три разные роли:
1. provisioning role — создание PostgreSQL database;
2. migration role — владелец новой database и выполнение Alembic;
3. runtime role — только CRUD-доступ (Create, Read, Update, Delete — операции создания, чтения, изменения и удаления данных) к бизнес-таблицам.

Создание database защищено PostgreSQL advisory lock и повторной проверкой владельца. Имена баз проверяются по безопасному формату и экранируются dialect identifier preparer. После миграции назначаются runtime grants; runtime role не получает права изменять tenant_database_identity.

Добавлена Tenant ORM-модель (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) TenantDatabaseIdentity — неизменяемый marker с tenant ID (Identifier — идентификатор объекта или записи), placement ID (Identifier — идентификатор объекта или записи) и database instance ID (Identifier — идентификатор объекта или записи). Provisioner создаёт его идемпотентно либо отклоняет несовпадающий marker. Модель и таблица включены в Tenant baseline revision tenant_0001.

### 21.5. Migration orchestration

- Core и Tenant Alembic env используют разные fail-closed URL (Uniform Resource Locator — адрес ресурса в сети) и независимые version tables.
- В обе online migration chains добавлен transaction-scoped PostgreSQL advisory lock, сериализующий миграции одной физической базы.
- Tenant migration runner запускает Alembic отдельным subprocess с CRYSTAL_TENANT_DATABASE_URL; legacy и Core DB (Database — база данных) URLs удаляются из child environment. Timeout/cancellation завершают migration subprocess. stdout/stderr не копируются в operation ledger или API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) errors.
- ProductMigrationManifest validator подключён к Product Registry installation/upgrade и к самому worker. Release declarations с SHA-256 checksum для CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами), Tasks и Warehouse проверяют revision availability, source path containment, checksum, revision ID (Identifier — идентификатор объекта или записи), branch label, Alembic ancestry и dependency order.
- Tenant baseline `tenant_0001` включает 14 общих Tenant-таблиц; product revisions включают CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) — 11 таблиц (`crm_0001`), Tasks — 6 (`tasks_0001`), Warehouse — 2 (`warehouse_0001`). Все 33 актуальные Tenant ORM-таблицы (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) распределены между четырьмя revisions.
- Tenant baseline и product revisions оформлены отдельными explicit Alembic snapshots с явным описанием всех колонок, типов, defaults, constraints, FK (Foreign Key — внешний ключ, связывающий записи таблиц) и индексов; runtime metadata reflection и `TenantBase.metadata.create_all()` не используются.
- Tenant revision graph имеет общий baseline и отдельные product heads. CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) зависит от baseline; Tasks и Warehouse зависят от CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами). Warehouse остаётся optional и не применяется при provisioning.
- Статическая сверка исходников подтвердила совпадение 33 Tenant table names и column sets; для Core baseline совпали все 8 Core tables и column sets. Проверены наборы check/FK (Foreign Key — внешний ключ, связывающий записи таблиц)/unique constraints и индексов; FK (Foreign Key — внешний ключ, связывающий записи таблиц), объявленные в ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) как column-level `ForeignKey`, в migration snapshot представлены эквивалентными именованными `ForeignKeyConstraint`.
- Provisioner применяет только `tenant_0001`, а не неоднозначный `head`; это не устанавливает optional products автоматически. Проверка schema revision поддерживает несколько строк в Alembic version table.
- Product Registry `install_product()` и `upgrade_product()` до изменения installation state валидируют release manifest, проверяют entitlement/dependencies и наличие ready Tenant DB (Database — база данных). Затем в Core DB (Database — база данных) создаётся durable `migrate` operation с product/revision/branch/checksum-bound данными; Tenant installation переводится в `installing`.
- Worker повторно валидирует product manifest и digest, проверяет TenantDatabaseIdentity, запускает Alembic только для нужной product branch (`crm_0001`, `product_tasks@head` или `product_warehouse@head`), проверяет запись revision и финализирует TenantProductInstallation с runtime credentials. Статус и manifest version обновляются только после успешной миграции; audit и Outbox записываются в той же Tenant transaction.
- При terminal failure worker выполняет компенсацию: удаляет незавершённую новую установку либо возвращает прежний lifecycle status для upgrade. Повторный запуск после успешной миграции идемпотентен.
- Legacy monolithic режим сохраняет прежний metadata bootstrap, поскольку product schema уже находится в legacy migration chain; product schema upgrade через новый TDM (Tenant Database Manager — менеджер баз данных организаций) workflow в legacy режиме закрыт. В Core/Tenant режиме bootstrap выдаёт entitlement, но не отмечает продукт установленным до отдельной миграции.

**Оставшиеся блокировки:** production VaultSecretProvider добавлен, но фактическое подключение Vault и выдача runtime identity ещё не выполнены. Product migration workflow подключён, но миграции не применялись и не проверялись на отдельной Tenant DB (Database — база данных). Worker пока не обрабатывает validate/backup/restore/move/decommission; registration и Membership deactivation остаются отдельными cross-DB (Database — база данных) workflows. Production SecretProvider реализован адаптером Vault KV v2 поверх существующего SecretProvider contract; его эксплуатационное подключение требует Vault endpoint, AppRole/Vault Agent token file и настроенного KV mount.

### 21.6. Текущий статус

TDM (Tenant Database Manager — менеджер баз данных организаций)-4 — [~]. Core baseline `core_0001`, Tenant baseline `tenant_0001` и product revisions `crm_0001`/`tasks_0001`/`warehouse_0001` подготовлены как явные snapshots. Статическая сверка подтвердила 8 Core и 33 Tenant ORM-таблицы (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных), наборы колонок и продуктовые зависимости; SHA-256 всех product revisions проверены. Product Registry install/upgrade подключён к release-bound ProductMigrationManifest: до постановки операции проверяются checksum, revision, branch label, Alembic ancestry, schema version и зависимости. Durable Core `migrate` operation обрабатывается TDM (Tenant Database Manager — менеджер баз данных организаций) worker: миграция выполняется по конкретной product branch, Tenant identity проверяется до Alembic, Tenant Product Registry/audit/Outbox финализируются после успеха; terminal failure компенсируется, повторный запуск идемпотентен. Provisioning по-прежнему применяет только Tenant baseline. Worker пока поддерживает `provision` и product `migrate`; VaultSecretProvider для production реализован, но подключение Vault ещё не настроено. Обработчики validate/backup/restore/move/decommission и cross-DB (Database — база данных) workflows регистрации/Membership deactivation остаются незавершёнными. Миграции не применялись, Core/Tenant DB (Database — база данных) не подключались, Tenant DB (Database — база данных) не создавались, данные не перемещались. Тесты, линтеры, type checks и сборки не запускались. Следующий шаг TDM (Tenant Database Manager — менеджер баз данных организаций)-4 — обработчики validate/backup/restore/move/decommission и cross-DB (Database — база данных) workflows регистрации и Membership deactivation. Проверка на изолированной тестовой базе выполняется только после отдельного разрешения.


## 22. Актуализация SecretProvider — Vault KV v2

**Дата:** 28.12.2026  
**Статус:** production adapter реализован в коде; эксплуатационное подключение Vault и выдача credentials ещё не выполнены.

Существующий SecretProvider из backend/app/platform_core/database_registry/ports.py сохранён как единственный контракт. Новый интерфейс не вводился. Реализация VaultSecretProvider добавлена в database_registry/secrets.py и использует HashiCorp Vault KV v2.

### 22.1. Runtime selection

- local / test: EnvironmentSecretProvider, без обращения к Vault.
- staging / production: VaultSecretProvider; отсутствие адреса Vault или способа аутентификации приводит к fail-closed ошибке при composition.
- create_secret_provider() является единой точкой выбора реализации для Tenant resolver и provisioning worker.
- HTTP-клиент (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) Vault использует HTTPS, проверку TLS-сертификата (Transport Layer Security — протокол защиты сетевого соединения), ограниченный timeout и запрещённые redirects.
- Ошибки Vault преобразуются в безопасные сообщения без записи token, password или HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) response body в operation ledger/logs.
- Предпочтительный способ выдачи токена — Vault Agent auto-auth и token file. Статический token допускается настройкой CRYSTAL_VAULT_TOKEN как аварийный/контролируемый вариант; его не следует хранить в репозитории или обычном .env.
- Поддерживаются Vault namespace и собственный CA bundle.

### 22.2. Конфигурация

- CRYSTAL_VAULT_ADDRESS — HTTPS endpoint Vault.
- CRYSTAL_VAULT_TOKEN_FILE — путь к token file, созданному Vault Agent (предпочтительно).
- CRYSTAL_VAULT_TOKEN — альтернативный статический token.
- CRYSTAL_VAULT_KV_MOUNT — имя KV v2 mount, по умолчанию secret.
- CRYSTAL_VAULT_NAMESPACE — namespace, если используется Vault Enterprise.
- CRYSTAL_VAULT_CA_BUNDLE — путь к CA bundle для внутреннего PKI.
- CRYSTAL_VAULT_TIMEOUT_SECONDS — timeout запроса.

secret_ref в Core Database Registry задаётся как путь относительно KV mount, например crystal/tenants/<tenant-id (Identifier — идентификатор объекта или записи)>/runtime, crystal/tenants/<tenant-id (Identifier — идентификатор объекта или записи)>/migration и crystal/clusters/<cluster-code>/provisioning. Значения KV v2 содержат JSON (JavaScript Object Notation — формат обмена структурированными данными)-поля username и password. В Core DB (Database — база данных) остаются только ссылки; сами credentials хранятся в Vault.

### 22.3. Границы готовности

Реализация адаптера и его composition wiring не означает, что Vault уже развернут или подключён. До production rollout необходимо создать KV v2 mount и политики с минимальными правами, настроить Vault Agent authentication/token file, записать provisioning/migration/runtime secrets, внести соответствующие secret refs в Database Registry и выполнить отдельную проверку доступа. Тесты, линтеры, type checks, Python-команды и сборки в рамках этой работы не запускались.

Остальные незавершённые части TDM (Tenant Database Manager — менеджер баз данных организаций)-4 не закрываются этим изменением: operation handlers validate, backup, restore, move, decommission, а также cross-DB (Database — база данных) workflows регистрации организации и Membership deactivation остаются отдельными задачами. Core/Tenant migrations не применялись; production базы не подключались.


## 23. TDM (Tenant Database Manager — менеджер баз данных организаций)-4 — lifecycle operations и межбазовые workflows

**Дата:** 28.12.2026  
**Статус:** production-код обработчиков и saga orchestration добавлен; эксплуатационные prerequisites и runtime verification не закрыты. TDM (Tenant Database Manager — менеджер баз данных организаций)-4 остаётся [~].

### 23.1. Durable worker operations

TenantProvisionOperationHandler обрабатывает provision, migrate, validate, backup, restore, move, decommission и deactivate_membership. Все типы включены в claim allowlist worker и CheckConstraint Core baseline core_0001.

- validate: проверяет TenantDatabaseIdentity, Core placement, раздельность provisioning/migration/runtime roles, ownership Tenant DB (Database — база данных), полномочия migration role, возможность управления ролями/базами provisioning role, schema revision, runtime privileges, неизменяемость identity marker и отсутствие CONNECT к другим базам crystal_*.
- backup: запускает pg_dump в custom format с consistent snapshot, считает SHA-256 и сохраняет артефакт в S3-compatible (Simple Storage Service — интерфейс объектного хранилища данных) storage. Обязательны SSE-KMS (Key Management Service — сервис управления криптографическими ключами) и S3 (Simple Storage Service — интерфейс объектного хранилища данных) Object Lock GOVERNANCE с retention по умолчанию 30 дней. В object metadata сохраняются tenant/placement/database-instance IDs, размер и checksum. Повтор операции переиспользует существующий проверенный артефакт.
- restore: принимает только успешную backup operation того же tenant и placement; проверяет object metadata, KMS (Key Management Service — сервис управления криптографическими ключами)/Object Lock, SHA-256 и database-instance ID (Identifier — идентификатор объекта или записи); восстанавливает в отдельную БД с именем crystal_restore_{operation_id.hex[:16]} через pg_restore --single-transaction. Перед cutover переводит placement в restoring, блокирует новые Tenant sessions и дожидается завершения активных транзакций, применяет runtime grants и только затем меняет database_name/placement_version и возвращает ready. Старую БД автоматически не удаляет.
- move: целевая БД получает имя crystal_move_{operation_id.hex[:16]}; сначала переводит placement в moving, блокирует новые Tenant sessions и дожидается завершения активных транзакций; затем делает backup, восстанавливает его на активный target cluster, проверяет identity/schema/roles и атомарно переключает Core placement, secret refs, placement_version и credential_version. После cutover placement возвращается в ready; source DB (Database — база данных) сохраняется для retention и отдельного decommission. При terminal failure maintenance снимается только после повторной успешной validate исходной БД.
- decommission: требует approval reference, подтверждения retention, clearance legal hold и ссылки на успешную backup или move operation. Перед удалением проверяет S3 (Simple Storage Service — интерфейс объектного хранилища данных) artifact checksum, KMS (Key Management Service — сервис управления криптографическими ключами), Object Lock и активный retention, сверяет database-instance ID (Identifier — идентификатор объекта или записи), затем проверяет owner и TenantDatabaseIdentity. Текущую БД можно удалить только при неактивной Organization и placement в deleting. Для старой БД после move передаются её cluster ID (Identifier — идентификатор объекта или записи) и исходные migration/runtime secret refs; после DROP DATABASE удаляются tenant-scoped roles и только те Vault secrets, которые больше не используются текущим placement.
- Все PostgreSQL maintenance commands имеют ограниченный timeout, не включают credentials в argv и не пишут stdout/stderr в application logs. Нужны PostgreSQL 15+ и системные pg_dump/pg_restore в PATH worker; PostgreSQL 15+ нужен для безопасного владения public schema через pg_database_owner.

### 23.2. Backup storage configuration

- CRYSTAL_TDM_BACKUP_S3_BUCKET — bucket.
- CRYSTAL_TDM_BACKUP_S3_KMS_KEY_ID — обязательный KMS (Key Management Service — сервис управления криптографическими ключами) key.
- CRYSTAL_TDM_BACKUP_S3_REGION и CRYSTAL_TDM_BACKUP_S3_ENDPOINT_URL — регион/совместимый endpoint.
- CRYSTAL_TDM_BACKUP_S3_PREFIX — object prefix.
- CRYSTAL_TDM_BACKUP_RETENTION_DAYS — retention 30 дней по умолчанию.
- CRYSTAL_TDM_BACKUP_TEMP_DIR и CRYSTAL_TDM_DATABASE_COMMAND_TIMEOUT_SECONDS — локальный временный каталог и timeout.
- CRYSTAL_TDM_CONNECTION_DRAIN_SECONDS — максимальное ожидание завершения активных транзакций перед restore/move cutover (60 секунд по умолчанию).

Bucket должен иметь включённые versioning и Object Lock; worker identity нужны права на multipart upload, read/head, KMS (Key Management Service — сервис управления криптографическими ключами) encrypt/decrypt и Object Lock retention. При отсутствии bucket/KMS (Key Management Service — сервис управления криптографическими ключами) backup/restore/move завершаются fail-closed. Само добавление адаптера не создаёт bucket, KMS (Key Management Service — сервис управления криптографическими ключами) key, IAM policy или retention policy.

### 23.3. Core → Tenant registration saga

- POST /auth/register в Core/Tenant режиме создаёт Core User, Organization (пока is_active=false), owner Membership, TenantDatabasePlacement и durable provision operation в одной Core transaction.
- Для tenant создаются уникальные migration/runtime role names и случайные пароли. Secret refs сохраняются в Registry, credentials записываются через SecretProvider.store() в Vault KV v2. При неуспешной Core transaction выполняется best-effort cleanup записанных Vault secrets.
- Provisioner создаёт PostgreSQL roles с tenant-bound role comments, проверяет их атрибуты, создаёт БД, применяет Tenant baseline и runtime grants.
- После baseline Worker проверяет релизные manifests и применяет схемы стартовых продуктов в порядке зависимостей. При текущих defaults это CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) и Tasks; Warehouse не устанавливается. Только после этого Worker создаёт tenant defaults: entitlements, installation/configuration уже подготовленных продуктов, typed Relationship policies, CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) pipeline и tenant audit marker. Повторный запуск распознаёт применённые ревизии и их предков, не пытаясь повторно обновлять базу к более раннему baseline.
- Только после успешного Tenant seed и complete_operation Core transaction переводит placement в ready и Organization в is_active=true. Endpoint возвращает HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) 202 и provisioning_status=provisioning.
- Core registration требует CRYSTAL_CORE_DATABASE_URL, CRYSTAL_TDM_DEFAULT_CLUSTER_CODE, CRYSTAL_TDM_TENANT_SECRET_PREFIX и настроенный Vault. В API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) значение CRYSTAL_TDM_WORKER_ENABLED остаётся false: постановка задания не зависит от запуска Worker в этом процессе. Отдельный Worker запускается с true и получает cluster provisioning secret с отдельной PostgreSQL superuser identity из Vault; эта identity нужна для создания/удаления tenant roles/databases и безопасного drain соединений. API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) не получает provisioning credentials; для регистрации ему нужны права создания migration/runtime secrets в выделенном tenant prefix и удаления созданных секретов при откате. EnvironmentSecretProvider намеренно не поддерживает сохранение генерируемых credentials; Core registration в local/test без managed secret store остаётся закрытой.

### 23.4. Core Membership deactivation saga

- API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) деактивации выполняет Core Membership update и enqueue deactivate_membership operation в одной Core transaction. Membership сохраняется, физическое удаление не выполняется.
- Worker обрабатывает Tenant DB (Database — база данных) отдельно: создаёт идемпотентный notice и snapshot всех Deal/Task owner и participant assignments. Назначения не очищаются и не переназначаются автоматически.
- Notice хранится в Tenant DB (Database — база данных); owner/admin вручную переназначает или снимает каждое назначение. При обработке нового assignee его активное Membership проверяется отдельной Core session.
- Tenant step повторяем: уникальный notice по tenant/user предотвращает дублирование. При terminal failure operation можно повторно поставить в очередь повторным запросом деактивации.
- Для начала saga требуется готовая Tenant placement; для последующей обработки используются durable retries worker.

### 23.5. Оставшиеся ограничения и эксплуатационная готовность

1. Core/Tenant DB (Database — база данных) физически не подключались, миграции не применялись, тестовая база не проверялась.
2. Vault, KV mount, policies, Vault Agent identity, tenant secret values и cluster provisioning secret должны быть настроены в реальной среде.
3. S3 (Simple Storage Service — интерфейс объектного хранилища данных) bucket/KMS (Key Management Service — сервис управления криптографическими ключами)/Object Lock/versioning/IAM и PostgreSQL client binaries должны быть подготовлены оператором.
4. Platform-admin HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) для validate/backup/restore/move/decommission, журнала, retry и cancel добавлен в `app/api/v1/endpoints/tdm_admin.py`; доступ ограничен allowlist Platform Operators, decommission требует двух разных операторов. UI (User Interface — пользовательский интерфейс) панели реализован в `frontend/src/modules/platform/pages/TDMAdminPage.vue`, подключён к маршруту и показывается только после успешной проверки Platform Operator. Отдельный legal-hold registry пока отсутствует.
5. Legal-hold/retention clearance для decommission пока передаётся как обязательные approval flags в trusted operation payload; отдельный реестр legal holds и интеграция с юридическим процессом не реализованы.
6. Нет runtime-результатов тестов, Ruff или mypy для текущих изменений; никакие тесты, миграции, сборки и новые процессы не запускались.

TDM (Tenant Database Manager — менеджер баз данных организаций)-4 не переводить в [x] до настройки эксплуатационных prerequisites, закрытия approval/API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) поверхности и разрешённой проверки на изолированной тестовой базе.

## 24. Административный API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) TDM (Tenant Database Manager — менеджер баз данных организаций) и изолированный runtime Worker

**Дата:** 28.12.2026  
**Статус:** административный API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и отдельная точка запуска Worker добавлены; UI (User Interface — пользовательский интерфейс), развёртывание инфраструктуры и изолированная runtime-проверка остаются открытыми. TDM (Tenant Database Manager — менеджер баз данных организаций)-4 остаётся [~].

### 24.1. Доступ Platform Operator

- Администрирование TDM (Tenant Database Manager — менеджер баз данных организаций) относится к глобальному Platform Core. Роли tenant `owner` и `admin` не дают платформенных полномочий.
- Доступ к API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) контролируется явным allowlist UUID (Universally Unique Identifier — универсальный уникальный идентификатор) через `CRYSTAL_TDM_PLATFORM_ADMIN_USER_IDS` (список через запятую). Пустой или некорректный allowlist закрывает доступ.
- Доступ получают только активные Core-пользователи, UUID (Universally Unique Identifier — универсальный уникальный идентификатор) которых включён в allowlist.
- Разрушительная операция decommission требует второго, отличного от инициатора активного Platform Operator. Его отдельный bearer token передаётся в `X-TDM-Approver-Authorization`; инициатор использует обычный `Authorization`.
- Ссылка на согласование, инициатор, согласующий, tenant и operation ID (Identifier — идентификатор объекта или записи) записываются в Platform Audit и durable operation payload. Отдельного реестра legal holds пока нет; подтверждение оператора дополнительно сверяется обработчиком с S3 (Simple Storage Service — интерфейс объектного хранилища данных) Object Lock/legal-hold metadata.

### 24.2. Административный API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)

Базовый путь: `/api/v1/platform/tdm`.

- `GET /operations` — журнал операций с фильтрами tenant/status и ограниченным limit.
- `GET /operations/{operation_id}` — состояние операции.
- `POST /tenants/{tenant_id}/validate` и `/backup` — постановка lifecycle-операций в очередь.
- `POST /tenants/{tenant_id}/restore` — допускается только успешная backup operation того же tenant и placement.
- `POST /tenants/{tenant_id}/move` — требуется другой активный target cluster; имена target DB (Database — база данных) и Vault secret refs детерминированно формируются из idempotency key.
- `POST /tenants/{tenant_id}/decommission` — для текущей БД требует неактивную Organization; для старой source DB (Database — база данных) после move принимает успешную move operation. В обоих случаях проверяет backup artifact, retention/legal hold и требует двух разных Platform Operators.
- `POST /operations/{operation_id}/retry` — повтор только failed lifecycle operations при безопасном состоянии placement.
- `POST /operations/{operation_id}/cancel` — отмена только queued/retry lifecycle operations; при отмене decommission placement возвращается из deleting в ready.

Каждый запрос создания операции обязан передавать `Idempotency-Key`. Ключ ограничен tenant и инициатором. API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) не возвращает operation payload/result, чтобы не раскрывать Vault paths и внутренние backup metadata.

### 24.3. Отдельный процесс Worker

- FastAPI больше не запускает привилегированный TDM (Tenant Database Manager — менеджер баз данных организаций) Worker внутри lifespan.
- Отдельная точка запуска: `python -m app.platform_core.database_registry.worker_main`.
- Для API-процесса (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) требуется `CRYSTAL_TDM_WORKER_ENABLED=false`; для Worker — `true` и явно заданный `CRYSTAL_CORE_DATABASE_URL`.
- Worker явно регистрирует встроенные продукты до обработки заданий. API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) может ставить операции в Core-очередь независимо от своего флага запуска Worker; остановленный Worker не выполняет задания, они ожидают обработки.
- При старте Worker проверяет наличие Core Registry tables и собирает Vault/S3 (Simple Storage Service — интерфейс объектного хранилища данных)/PostgreSQL adapters. JWT (JSON (JavaScript Object Notation — формат обмена структурированными данными) Web Token — формат подписанного токена для передачи сведений об аутентификации) signing secret API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) ему не требуется.
- Отдельные конфигурационные шаблоны API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), Worker и isolated Worker находятся в `backend/deploy/tdm/`.

### 24.4. Что остаётся до закрытия TDM (Tenant Database Manager — менеджер баз данных организаций)-4

Подготовлен [сценарий изолированной приёмки](<../backend/deploy/tdm/ACCEPTANCE.md>) и отдельный контроль конфигурации без подключения к сервисам. Для кода регистрации и предварительных проверок выполнены 26 unit-проверок без БД; все прошли. Сам контур и сценарии с PostgreSQL/Vault/S3 (Simple Storage Service — интерфейс объектного хранилища данных) не запускались. Перед началом нужны согласованный шаг начального заполнения Registry/операторов и отдельные разрешения на операции с базами; наличие сценария не закрывает перечисленные ниже задачи.

1. Добавить постоянный реестр legal holds/retention approvals и контролируемый lifecycle согласования; сейчас используются двухстороннее подтверждение и S3 (Simple Storage Service — интерфейс объектного хранилища данных) legal-hold metadata.
2. Добавить lookup/select для tenant и database clusters; текущая форма принимает их UUID (Universally Unique Identifier — универсальный уникальный идентификатор) напрямую.
3. Создать отдельные Core/Tenant PostgreSQL, Vault, S3 (Simple Storage Service — интерфейс объектного хранилища данных) Object Lock и KMS (Key Management Service — сервис управления криптографическими ключами) resources по deployment templates.
4. Настроить отдельные Core DB (Database — база данных), Vault Agent и IAM identities для API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и Worker.
5. Применить Core/Tenant baseline migrations только после отдельного разрешения, затем провести согласованную isolated acceptance-проверку.
6. Проверить восстановление после ошибок и компенсационные сценарии, не затрагивая production DB (Database — база данных).

В рамках этой работы процессы, тесты, сборки, миграции и внешняя инфраструктура не запускались и не изменялись.


## 25. Работающий локальный контур на 29.12.2026

Локальный проект переведён с общей базы на отдельную `crystal_platform_core` и отдельную базу каждой организации. Исходная `crystal_crm` сохранена как legacy-источник. Глобальные учётные записи, организации, членство и сессии перенесены; новые бизнес-данные Tenant DB (Database — база данных) созданы заново с разрешения пользователя.

### 25.1. Применённые схемы и процессы

- Core: `core_0001`.
- Три исходные организации: `tenant_0001 → crm_0001 → tasks_0001`.
- Четвёртая организация создана обычной HTTP-регистрацией (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) через отдельный Worker. В ней дополнительно установлен и активирован WMS (`warehouse_0001`); в исходных организациях WMS (Warehouse Management System — система управления складом) не включён.
- `npm run dev` запускает API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), отдельный TDM (Tenant Database Manager — менеджер баз данных организаций) Worker и Frontend. В Windows локальный Worker изолирован от console interrupt при перезапуске API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами).
- `npm run migrate` запускает только настроенную Core chain; product migrations выполняет Worker по реестру. Legacy chain к Core не применяется.
- Tenant Event Worker обходит ready placement активных организаций и обрабатывает Outbox/Inbox/retention в соответствующей базе. Отдельный Core Outbox ещё не реализован.

### 25.2. Локальные credentials

Для local/test добавлен FileSecretProvider по существующему SecretProvider contract. API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и отдельный Worker читают одно локальное хранилище `backend/storage/tdm-secrets`, исключённое из Git; сохранение выполняется атомарно. Это dev/test adapter, а не production Secret Manager. Staging/production продолжают использовать Vault KV v2.

Локальный переход выполняется `python -m app.platform_core.database_registry.local_transition` из `backend`. Он разрешён только для local окружения и исходного `crystal_crm` на loopback PostgreSQL, требует административное подключение через pgpass/PGSERVICE, создаёт Core DB (Database — база данных), отдельную provisioning role, placement и durable provision operations. Учётные записи копируются без публикации credentials; `.env` переключается на Core. Предварительное разрешение на миграции и изменение данных обязательно.

### 25.3. Фактически проверено

- Core/Tenant/product migrations применены на PostgreSQL 18.
- Старые пользователи входят в приложение; профиль, организация, продукты, CRM-воронки (Customer Relationship Management — система управления взаимоотношениями с клиентами), компании и задачи доступны через API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами).
- Создание компании и задачи возвращает 201; чужой tenant context — 403.
- Обычная регистрация возвращает 202; отдельный Worker создаёт БД/роли/схемы, после завершения продукты доступны с 200.
- Validate четырёх Tenant DB (Database — база данных) подтверждает identity, разделение ролей, версии и отсутствие CONNECT к другим managed DB (Database — база данных).
- Runtime credentials подключаются к собственной базе; подключения к другой Tenant DB (Database — база данных) и Core отклоняются.
- Entitlement → install через API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) → отдельная product migration → activate WMS (Warehouse Management System — система управления складом) прошли в проверочной организации.
- Продуктовые configurations записываются после flush установки; Core placement/membership — после flush Organization/User.
- Исправлены PostgreSQL identifier limit в Core baseline и явные типы параметров в PostgreSQL format для DDL (Data Definition Language — язык определения структуры данных) ролей.

Эти результаты подтверждают локальный рабочий сценарий. Production Vault/S3 (Simple Storage Service — интерфейс объектного хранилища данных)/KMS (Key Management Service — сервис управления криптографическими ключами), backup/restore/move/decommission, массовые сбои, нагрузочные лимиты и полный Core Outbox требуют дальнейшей приёмки. Полноценные складские документы, движения и остатки относятся к отдельному продуктовому этапу P1.

Подробный [отчёт о локальном переходе](<_archive/2026-12-29/Локальный переход на Core и базы организаций.md>) содержит изменения, проверки и ограничения.
