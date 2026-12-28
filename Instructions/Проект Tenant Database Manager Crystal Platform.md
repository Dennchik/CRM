# Проект Tenant Database Manager Crystal Platform

**Статус:** implementation baseline v0.2 — технические defaults зафиксированы; production rollout gated  
**Дата:** 28.12.2026  
**Область:** Platform Core, Tenant Database Manager, Backend infrastructure, migrations, operations  
**Источник архитектурных решений:** `Архитектура ядра Crystal Platform.md`, разделы 2.3 и 5.3–5.4.

> Целевая модель — отдельная Platform Core DB и отдельная Tenant DB для каждой организации. Документ фиксирует технические решения для реализации и безопасный путь перехода. Наличие кода TDM, отдельных баз или provisioning не предполагается до фактической реализации и проверок. Консервативные параметры реализации приведены в разделе 15; они не являются SLA. Production cutover запрещён до подключения production Secret Manager, проверки backup/restore и rehearsal переноса данных.

---

## 1. Цель и границы

Tenant Database Manager (TDM) обеспечивает физическое размещение данных организаций в отдельных PostgreSQL databases и безопасную работу Backend с выбранной базой.

Целевая модель уже утверждена на уровне платформы:

- одна Platform Core DB для глобальной идентичности и управления организациями;
- одна Tenant DB на каждую организацию;
- несколько управляемых PostgreSQL-кластеров могут обслуживать множество Tenant DB;
- отдельный PostgreSQL server/instance на каждую организацию не требуется;
- приложения остаются модульным монолитом;
- межпродуктовые взаимодействия между разными Tenant DB выполняются через публичные контракты и события, а не через cross-database FK.

TDM — инфраструктурная подсистема Platform Core. Она не владеет бизнес-данными CRM, Tasks, WMS и других продуктов и не реализует их бизнес-операции.

### Не входит в первую реализацию

- переход к микросервисам;
- отдельный PostgreSQL cluster для каждого клиента по умолчанию;
- автоматическое горизонтальное шардирование таблиц внутри одной Tenant DB;
- распределённые транзакции / two-phase commit между Core DB и Tenant DB;
- автоматическое перемещение баз по нагрузке без управляемой операции;
- изменение пользовательских бизнес-сценариев CRM/Tasks, не требуемое разделением хранилищ.

## 2. Подтверждённое исходное состояние

### 2.1 Реализовано сейчас

- Backend — FastAPI + SQLAlchemy Async + PostgreSQL + Alembic, модульный монолит.
- `backend/app/core/database.py` предоставляет кешируемые `get_engine()`, `get_session_factory()` и общий `get_db_session()`.
- Единственный адрес БД поступает из `CRYSTAL_DATABASE_URL`; создаётся один Engine/pool на процесс.
- `TenantContext` содержит `tenant_id`, `user_id`, `role_code`.
- `get_verified_tenant_context()` проверяет активного пользователя и Membership по общей БД после чтения `X-Tenant-ID`.
- Большинство API dependencies и продуктовых сервисов получают одну и ту же модель `AsyncSession`.
- `Product Registry` хранит tenant entitlement, installation и configuration в общей БД.
- Alembic использует один migration chain и один `CRYSTAL_DATABASE_URL`.
- Event Worker получает один `async_sessionmaker` и работает с общей БД.
- ORM metadata объединяет модели Identity, Product Registry, CRM, Tasks, Activities, Audit, Events и Relationships в одном `Base`.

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

Core DB и Tenant DB имеют отдельные SQLAlchemy Engine, connection pools, metadata ownership и migration lifecycle. Они не объединяются в один ORM Session.

## 4. Владение данными и предварительная классификация

Классификация основана на утверждённой архитектуре и текущих ORM-моделях. Перед физическим переносом она должна быть проверена по каждой таблице и FK.

### 4.1 Platform Core DB

| Область | Сущности / таблицы | Причина |
|---|---|---|
| Identity | `users`, `auth_sessions` | Глобальная учётная запись и аутентификация |
| Organizations | `organizations`, `memberships` | Организация и членство пользователя |
| Platform authorization | системные роли, permissions и назначения, если они глобальны | Общая модель доступа |
| Product Registry | `tenant_product_entitlements`, `tenant_product_installations`, `tenant_product_configurations` | Управление доступностью и конфигурацией продуктов |
| Database Registry | кластеры, размещения, provisioning operations, migration status | Control plane TDM |
| Platform audit | события входа, безопасности, глобальные административные действия | Аудит ядра |
| Platform events | Core Outbox/Inbox/Delivery для глобальных операций | События без бизнес-транзакции конкретной Tenant DB |
| Platform integrations | глобальные API clients, connection metadata и ссылки на секреты | Управление интеграциями платформы |

Секреты подключения не хранятся в таблицах открытым текстом. Core DB хранит только secret reference / идентификатор секрета в Secret Manager.

### 4.2 Tenant DB

В каждой Tenant DB находятся данные одной организации:

- CRM: Company, Contact, ContactCompanyLink, Lead, Deal, Pipeline, PipelineStage, DealParticipant, DealTransition;
- Tasks & Projects: Task, TaskParticipant и связанные сущности проектов, тегов и шаблонов;
- Activities и комментарии, принадлежащие бизнес-объектам организации;
- tenant-local audit trail бизнес-операций;
- generic relationships, tenant policies и relationship lifecycle history;
- tenant-local Outbox, Inbox, EventDelivery и попытки доставки для событий бизнес-транзакций;
- настройки и данные подключённых продуктов, если это продуктовые данные, а не платформенная конфигурация.

Каждый продукт сохраняет владение своими моделями и таблицами. Размещение в одной Tenant DB не разрешает продуктам обращаться к внутренним таблицам друг друга.

### 4.3 Сущности, требующие отдельного разрезания

**MembershipDeactivationNotice / MembershipDeactivationAssignment.** Сейчас они находятся в `identity_access.models.py`, но содержат типы бизнес-назначений Deal/Task и обрабатывают переназначение. После разделения Membership остаётся в Core DB, а разбор и обработка назначений должны выполняться в каждой Tenant DB через продуктовые контракты. Core инициирует процесс событием; Tenant DB сохраняет локальный review/assignment ledger и историю. Существующие назначения не очищаются автоматически. Уведомление администратору организации строится по результатам tenant-local обработки.

**AuditLog.** Текущая таблица смешивает login/security и tenant business actions. Разделить на Platform Audit и Tenant Audit. Не пытаться выполнять единый SQL-запрос между базами; сводный аудит, если он потребуется, будет отдельным read model/проекцией.

**Outbox/Inbox.** Текущий OutboxEvent имеет FK на `organizations.id`, а бизнес-события записываются в транзакции CRM/Tasks. Такие события должны находиться в той же Tenant DB, что и бизнес-изменение; cross-database FK на Organization не сохраняется. `tenant_id` остаётся идентификатором в envelope, но проверяется через реестр/контекст. Для Core-операций нужен отдельный Core Outbox. Граница Inbox/Delivery определяется базой, в которой атомарно фиксируется side effect.

**Product Registry.** Каталог manifest и runtime providers остаются в коде приложения. Entitlement, installation, lifecycle и платформенная конфигурация организации находятся в Core DB. Продуктовые рабочие данные и настройки, непосредственно обслуживающие бизнес-процессы, остаются в Tenant DB.

**Пользовательские ссылки в бизнес-данных.** UUID пользователя и автора могут храниться в Tenant DB как внешние идентификаторы без FK на Core DB. Проверка существования пользователя и активного Membership выполняется через Core-контракт. Cross-database FK запрещены.

## 5. Публичные контракты доступа к базам

### 5.1 Разделение сессий

Целевой Backend предоставляет разные зависимости:

- `get_core_session()` — только Platform Core DB;
- `get_tenant_session(context)` — Tenant DB, выбранная по проверенному TenantContext;
- `get_verified_tenant_context(core_session, identity)` — проверка User и активного Membership только через Core DB;
- `get_tenant_database(tenant_id)` — внутренний resolver, недоступный HTTP-клиенту напрямую.

Названия предварительные; API контракты фиксируются при реализации.

### 5.2 Обязательная последовательность запроса

1. Получить и проверить access token.
2. Открыть Core DB session.
3. Найти глобального User и проверить его активность.
4. Проверить Membership пользователя в запрошенной организации.
5. Сформировать серверный TenantContext.
6. По tenant_id получить активное размещение из Database Registry.
7. Проверить состояние размещения и допустимость бизнес-доступа.
8. Получить/создать tenant Engine из управляемого pool cache.
9. Открыть Tenant DB session и выполнить бизнес-операцию.
10. Закрыть обе сессии; Engine остаётся в ограниченном пуле до idle eviction или shutdown.

До успешной проверки Membership нельзя открывать соединение с Tenant DB. Значения tenant_id, cluster_id, database name и connection URL не принимаются от Frontend как доверенные параметры маршрутизации.

### 5.3 Транзакционные правила

- Одна SQLAlchemy AsyncSession подключена ровно к одной базе.
- Нельзя передавать Core Session в продуктовый сервис или Tenant Session в Core service.
- Нельзя рассчитывать на единый commit для Core DB и Tenant DB.
- Внутри одной базы сохраняются обычные атомарные транзакции.
- Между базами применяются Outbox/Inbox, saga/process manager, idempotency key и compensating actions.
- Синхронный API не должен держать транзакцию Core DB открытой на время длительной операции Tenant DB.

Для операций, требующих обеих баз, сначала фиксируется авторитетный переход состояния в одной базе, затем асинхронный процесс доводит вторую сторону до согласованного состояния. Статус процесса и повторная обработка должны быть наблюдаемыми.

## 6. Tenant Database Registry

Registry размещается в Platform Core DB и хранит control-plane метаданные, но не открытые credentials.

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
- инициатор и audit correlation id.

### 6.4 Правила реестра

- UNIQUE(tenant_id) для активного placement.
- Состояния меняются только через TDM application service.
- Секреты хранятся в Secret Manager; в БД — только ссылки.
- Изменение placement увеличивает placement_version.
- Удалённое/неактивное размещение не выбирается для новых сессий.
- Ошибки registry трактуются fail-closed: запрос не переключается на произвольную или предыдущую базу.

## 7. Engine и connection pool manager

TDM управляет Engine/sessionmaker отдельно для каждого активного placement.

### 7.1 Ключ кэша

Минимальный ключ: `(tenant_id, placement_version, credential_version)`. Нельзя использовать только tenant_id: после переноса или ротации credentials старый Engine должен быть инвалидирован.

### 7.2 Требования к кэшу

- ограничение максимального числа Engine на процесс;
- idle TTL и LRU eviction;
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

Пулы локальны для процесса Backend. При нескольких API/worker процессах суммарный бюджет соединений умножается на число процессов. Поэтому лимиты задаются с учётом deployment topology и PostgreSQL/PgBouncer. PgBouncer рассматривается как инфраструктурный оптимизатор, а не как замена tenant routing и session lifecycle.

## 8. Provisioning организации

Создание Organization в Core DB не должно синхронно создавать базу и выполнять все миграции в HTTP-транзакции.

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

1. В Core DB создаются Organization, Membership владельца, placement intent и Provisioning Operation.
2. Core Outbox фиксирует `tenant.database.provision_requested` в той же Core-транзакции.
3. Provisioning worker выбирает кластер по capacity/policy и создаёт database с безопасным именем.
4. Создаёт runtime credential с минимальными правами и сохраняет secret reference.
5. Применяет Platform Tenant Base schema и обязательные migrations.
6. Применяет migrations подключаемых по умолчанию продуктов согласно их manifests.
7. Создаёт минимальные системные настройки и начальные записи Tenant DB.
8. Проверяет revision, обязательные таблицы, tenant identity marker и подключение runtime role.
9. Переводит placement и provisioning operation в READY.
10. Core API сообщает, что организация готова к работе.

### Идемпотентность и сбои

- Каждый шаг имеет operation_id и идемпотентен.
- Повторная доставка provisioning event не создаёт вторую базу.
- Worker использует lease/heartbeat и повторные попытки с backoff.
- Ошибка миграции не переводит базу в READY.
- Частично созданная база сохраняется для безопасного retry/diagnostics; автоматическое удаление разрешено только по явной compensating policy.
- Организация остаётся в состоянии provisioning и не получает доступ к бизнес-API до READY.
- Ручной retry и безопасное возобновление операции доступны администраторам платформы.

## 9. Миграции и версии схемы

Нужны два независимых migration domains:

1. **Core Alembic chain** — схема Platform Core DB.
2. **Tenant Alembic chain** — общая tenant base schema и продуктовые миграции.

### 9.1 Tenant migration manifest

Каждый продукт публикует декларативные migration metadata: продукт, версия схемы, минимальная Platform API version, dependencies, revision range и checksum. Выполняемый migration code остаётся trusted code, поставляемым вместе с приложением. Внешний произвольный код не загружается.

### 9.2 Выполнение

- Миграции выполняются deployment/provisioning orchestrator, не в пользовательском запросе.
- Для каждой Tenant DB используется advisory lock и отдельная connection с NullPool для migration runner.
- Сохраняются текущая revision, целевая revision, checksum, start/end, результат и safe error.
- Повторное выполнение проверяет revision и checksum; неизвестное состояние блокирует дальнейшее обновление.
- Порядок: tenant base → зависимости → миграции активных/устанавливаемых продуктов.
- Rollback не считается универсальной стратегией; destructive downgrade не запускается автоматически.
- Новая версия приложения должна поддерживать период совместимости схемы на время rolling deployment.

## 10. Outbox, Inbox и межбазовые процессы

### 10.1 Локальные события

Бизнес-событие CRM/Tasks записывается в Outbox той же Tenant DB и той же транзакцией, что и бизнес-изменение. Core-событие (регистрация организации, provisioning, изменение Membership, изменение placement) записывается в Core Outbox в Core-транзакции.

### 10.2 Доставка

- Worker получает перечень активных размещений через Core Registry.
- Он не держит один глобальный DB session на всё выполнение.
- Для каждого tenant открывает ограниченную Tenant DB session только на время конкретного batch.
- Polling всех Tenant DB по частому общему циклу не должен становиться постоянным решением при большом числе tenants. Предусмотреть scheduler/shard queue и справедливое распределение polling.
- Cross-database consumer использует Inbox в базе-получателе и idempotent handler.
- Если source delivery ACK и target inbox commit не могут быть атомарными, допускается повторная доставка; повтор должен безопасно завершаться как duplicate.
- Core и Tenant event envelopes сохраняют event_id, tenant_id, event_type, schema_version, occurred_at, producer, correlation_id и causation_id.

### 10.3 Membership lifecycle

Деактивация Membership фиксируется в Core DB и публикует событие. Tenant worker для соответствующей организации обрабатывает назначения в Deal/Task и других продуктах через их публичные contracts. Старые назначения остаются на месте. Tenant-local assignment review хранит перечень найденных назначений и результат ручной обработки. Core показывает статус обработки и направляет уведомление руководителю/ответственному администратору.

Поскольку организация имеет одну Tenant DB, fan-out по продуктам выполняется внутри этой базы, но через публичные application contracts, а не прямым чтением чужих таблиц.

## 11. Backup, restore и tenant move

### 11.1 Backup

- Политика backup назначается каждой Tenant DB и Core DB отдельно.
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
2. создание target DB и применение совместимой схемы;
3. initial copy / snapshot;
4. синхронизация изменений через PostgreSQL logical replication или контролируемый change log;
5. короткая фаза read-only/freeze writes;
6. проверка lag и consistency;
7. атомарное обновление placement_version и active placement в Core Registry;
8. инвалидирование старых pools во всех процессах;
9. smoke tests на новом размещении;
10. удержание source DB для rollback window, затем архивирование по policy.

До утверждения RPO/RTO и доступности logical replication нельзя обещать zero-downtime move.

## 12. Переход от текущей общей БД

Миграция должна быть поэтапной и обратимой настолько, насколько это практически возможно.

### Фаза A — подготовка control plane

- инвентаризация всех таблиц, FK, unique constraints, indexes, triggers, views и SQL statements;
- окончательная матрица Core/Tenant ownership;
- отдельные Core/Tenant metadata и Alembic chains;
- Registry и TDM contracts;
- Core/Tenant sessions без переключения production traffic;
- тестовый provisioning на `crystal_crm_test`.

### Фаза B — совместимость приложения

- разделение Core и Tenant dependencies;
- перенос Core-only операций на Core session;
- перенос бизнес-операций на Tenant session;
- устранение cross-database ORM joins/FKs;
- замена прямого использования `get_session_factory()` на явные Core/Tenant factories;
- адаптация worker, audit, event consumers и membership lifecycle;
- регрессионные тесты tenant isolation.

### Фаза C — перенос данных

- экспорт Core таблиц и tenant-owned данных из legacy DB;
- перенос Core сущностей в Core DB;
- разбиение бизнес-таблиц по tenant_id в соответствующие Tenant DB;
- сохранение UUID и исторических timestamps;
- преобразование cross-database FK в проверяемые UUID references;
- перенос/разделение audit и event streams;
- сверка количества строк, orphan references, уникальности и бизнес-инвариантов.

Для первого production cutover предпочтителен контролируемый maintenance window с запретом записи, финальным delta copy, проверками и переключением registry. Dual-write в две базы не использовать как default: он создаёт частичные записи и требует полноценного reconciliation protocol. Если downtime станет неприемлемым, online migration проектируется отдельным решением с CDC/replication и формальными гарантиями.

### Фаза D — включение маршрутизации

- включение Tenant DB routing для ограниченной тестовой организации;
- проверка авторизации, чтения/записи, событий, файлов и фоновых задач;
- постепенное подключение остальных тестовых tenants;
- production rollout только после согласованного cutover plan и backup/restore drill.

### Фаза E — завершение legacy

- запрет записи в legacy tenant tables;
- сохранение legacy DB read-only на согласованный срок;
- сверка отчётов и исторических данных;
- удаление legacy schema только после отдельного разрешения и завершения retention period.

## 13. Безопасность и отказоустойчивость

- Маршрутизация только по серверному verified TenantContext.
- Fail closed при отсутствии Registry mapping, неизвестном состоянии placement или недоступном Secret Manager.
- Runtime DB role не имеет CREATE DATABASE, SUPERUSER и прав миграционного владельца.
- Provisioning/migration role отделена от runtime role.
- Секреты не попадают в логи, traces, exceptions, audit details и ответы API.
- Tenant database name и connection URL не раскрываются клиенту.
- Pool key включает placement/credential version; stale pool не может продолжать работу после подтверждённого cutover.
- Таймауты ограничивают ожидание соединения; retry не повторяет неидемпотентную бизнес-операцию без idempotency key.
- Backup encryption, TLS, rotation и доступы к secret store обязательны.
- Health/readiness разделяют состояние Core DB, конкретной Tenant DB и общий статус приложения.
- Недоступность одной Tenant DB не должна останавливать запросы к другим организациям и Core API.
- Не использовать общий fallback на legacy DB при ошибке tenant routing.

## 14. Тестовая стратегия и критерии готовности

### Unit

- placement resolver: ready/not-ready/missing/moving/restore states;
- pool cache: reuse, concurrency, LRU/TTL eviction, version invalidation, dispose;
- secret resolution без утечки значений;
- provisioning state transitions, retry и idempotency;
- migration manifest compatibility и checksum validation.

### Integration

- две Tenant DB на одном PostgreSQL cluster;
- Core DB + две Tenant DB с разными tenants;
- один пользователь состоит в нескольких организациях;
- tenant A не может получить данные tenant B через подмену header, ID или cache key;
- проверка, что до Membership verification tenant pool не создаётся/не используется;
- Core Session не выполняет запросы к Tenant metadata и наоборот;
- product migrations запускаются только на нужной Tenant DB;
- Outbox/Inbox и worker работают на нескольких tenants;
- отказ одной Tenant DB не блокирует другую;
- перенос меняет placement_version и закрывает старый pool;
- restore не публикуется до завершения validation;
- Membership deactivation сохраняет старые назначения и требует ручной обработки.

### Operational

- connection budget соблюдается при заданном числе API/worker процессов;
- provisioning можно повторить после сбоя на каждом шаге;
- backup restore drill проходит на отдельной базе;
- tenant move имеет проверяемые source/target checksums и rollback procedure;
- все операции TDM имеют audit trail и correlation id.

### Критерии готовности TDM v1

1. Core DB и Tenant DB имеют независимые migration chains.
2. Registry однозначно и безопасно определяет active placement.
3. Все API получают Core/Tenant sessions явно и по назначению.
4. Нет неявных cross-database ORM joins, FK или shared session.
5. Pool manager ограничивает ресурсы и корректно инвалидирует Engine.
6. Provisioning идемпотентен, наблюдаем и восстанавливается после сбоев.
7. Worker и события поддерживают множество Tenant DB.
8. Backup/restore и перенос проверены на тестовом контуре.
9. Существующие tenant isolation, RBAC, Membership и продуктовые тесты проходят.
10. Данные не теряются, а назначения и история Membership сохраняют утверждённую семантику.

## 15. Зафиксированные технические defaults реализации v0.2

Архитектурное направление и начальные эксплуатационные defaults определены. Значения ниже обеспечивают безопасную реализацию, но не являются обещанием производительности или SLA.

### 15.1 Secret Manager

- В Backend вводится интерфейс `SecretProvider`; бизнес-код и TDM не читают секреты напрямую из таблиц.
- Для local/test допускается `EnvironmentSecretProvider`, разрешающий `secret_ref` в переменную окружения.
- Production-провайдер должен быть подключён к управляемому Secret Manager (Vault или cloud-native secret store). Пока он не настроен, production tenant routing и provisioning должны завершаться fail-closed.
- В Database Registry хранятся только `secret_ref`, credential version и служебные метаданные; connection URL, пароль и ключи не сохраняются в открытом виде.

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
- `idle_ttl = 300s`, LRU eviction и обязательный `engine.dispose()`;
- Core DB pool: `pool_size = 5`, `max_overflow = 5`.

Все значения конфигурируемы. Суммарный бюджет рассчитывается с учётом количества API/worker процессов и лимита PostgreSQL/PgBouncer. Pool cache без верхнего предела запрещён.

### 15.4 Backup, restore и удаление

- Backup policy Core DB и каждой Tenant DB независимы.
- Для начального эксплуатационного профиля целевой retention backup — 7 дней после фактического внедрения backup worker и проверки restore drill.
- RPO/RTO не объявляются и не гарантируются до автоматизации backup, проверки PITR и регулярных restore drills.
- Удаление организации переводит placement в quarantine/deleting; физическое удаление базы и backup не выполняется автоматически. Purge требует отдельной retention/legal-hold policy и явной административной операции.

### 15.5 Cutover и tenant move

- Первый перенос из legacy DB выполняется в maintenance window с запретом записи, финальным delta copy, reconciliation и проверкой restore.
- Dual-write в legacy и новые базы не используется.
- Zero-downtime/near-zero-downtime для первого cutover не обещается.
- Tenant move между clusters не входит в первоначальный runtime rollout; контракт операции и `placement_version` предусматриваются заранее, выполнение включается после отдельного rehearsal.

### 15.6 Владение данными и события

- Platform Core DB: Users, Organizations, Memberships, Auth Sessions, Product Registry control plane, Database Registry, Platform Audit и Core Outbox/Inbox.
- Tenant DB: CRM/Tasks/WMS data, tenant relationships/policies, бизнес-аудит и Tenant Outbox/Inbox/Delivery.
- Tenant-owned user references остаются UUID без cross-database FK; проверка активности пользователя и Membership выполняется через Core contracts.
- Деактивация Membership фиксируется в Core и инициирует событие. Обработка Deal/Task assignments выполняется в соответствующей Tenant DB; назначения автоматически не очищаются, ручная обработка сохраняется.
- Worker получает active placements через Core Registry и обрабатывает tenants ограниченными batch-сессиями; отказ одной Tenant DB не блокирует остальные.

### 15.7 Production gate

Production routing/cutover не включается, пока не выполнены все условия: production SecretProvider подключён; Core/Tenant migration chains независимы; runtime credentials ограничены; backup/restore drill пройден; миграция legacy данных сверена; tenant isolation и отказ одной Tenant DB проверены; worker и membership lifecycle работают через межбазовые Outbox/Inbox.

## 16. Graphify baseline и подтверждённые точки влияния

На момент анализа Graphify snapshot: `3d0536dd6c6bf21cf9f65c7a5d83f87549d3c03e`, freshness около одного часа. Snapshot не гарантированно включает последние незакоммиченные изменения; Graphify использован для навигации по индексированной архитектуре, а ключевые выводы сверены чтением локальных файлов.

Graphify показал:

- `get_engine()` / `get_session_factory()` — центральные database factories, связанные с API, lifespan, worker и большим числом тестов;
- `TenantContext` — общий контракт, используемый большим числом API endpoints и сервисов;
- `get_verified_tenant_context()` проверяет Membership через текущую общую сессию;
- `run_worker()` получает одну session factory и выполняет Event/Retention операции в одном DB scope;
- `Base` объединяет 34 ORM-модели из Platform, CRM, Tasks и инфраструктурных модулей;
- Product Registry операции блокируют и изменяют tenant installations в текущей общей базе;
- Alembic `env.py` строит engine из одного `CRYSTAL_DATABASE_URL`;
- membership deactivation сейчас напрямую читает Deal/Task и пишет notice/assignments в той же транзакции.

Graphify caller census неполон и помечен `partial`; его списки связей не являются доказательством полного охвата. Поэтому до реализации потребуется обновить индекс и дополнить анализ поиском прямых `get_session_factory()`, `get_db_session()`, `session.commit()`, raw SQL и FK по всей разрешённой области Backend (без `node_modules` и без анализа Vite).

## 17. Предлагаемая последовательность проектирования и реализации

1. **TDM-0 — зафиксировать implementation baseline:** ownership, cross-db events, audit, Membership lifecycle и консервативные технические defaults описаны в версии v0.2.
2. **TDM-1 — Core/Tenant metadata:** разделить ORM metadata и независимые migration domains; без переноса production данных.
3. **TDM-2 — Registry и pool manager:** cluster/placement registry, secret references, bounded Engine cache и тесты.
4. **TDM-3 — Session boundaries:** Core/Tenant dependencies, TenantContext routing, постепенное разделение API и сервисов.
5. **TDM-4 — Provisioning и migrations:** idempotent worker, tenant schema lifecycle, product migration manifests.
6. **TDM-5 — Events и background jobs:** Core/Tenant Outbox, worker scheduling, cross-database Inbox и membership workflow.
7. **TDM-6 — Data migration rehearsal:** копирование в тестовый контур, reconciliation и проверка восстановления.
8. **TDM-7 — Cutover readiness:** backup/restore drills, tenant move rehearsal, нагрузочные и security tests, план переключения.

Каждый этап завершается отдельным отчётом и не подразумевает автоматического применения миграций к основной БД. Тестовые миграции и проверки выполняются только на `crystal_crm_test` или отдельной временной тестовой базе. Применение миграций к любой постоянной базе требует отдельного разрешения.


## 18. Реализация TDM-1 — фактическое состояние на 28.12.2026

Подготовительный этап разделения ORM metadata и migration domains выполнен в исходном коде:

- `CoreBase` содержит глобальные модели `Organization`, `User`, `AuthSession` и `Membership`.
- `TenantBase` содержит tenant-owned CRM/Tasks/WMS, tenant Product Registry state, Relationship Service, tenant AuditLog/Outbox/Inbox и записи Membership deactivation workflow.
- `TenantEntityMixin.tenant_id` и ссылки tenant-моделей на Core users/organizations/memberships представлены UUID без межбазовых FK. Внутри Tenant DB сохранены FK между локальными бизнес-сущностями, event delivery и deactivation notice/assignment.
- `app/db/metadata.py` — единая точка импорта моделей для Alembic metadata domains.
- Core migrations: `alembic-core.ini`, `migrations_core/env.py`, `migrations_core/versions/`; единственный разрешённый URL — `CRYSTAL_CORE_DATABASE_URL`.
- Tenant migrations: `alembic-tenant.ini`, `migrations_tenant/env.py`, `migrations_tenant/versions/`; единственный разрешённый URL — `CRYSTAL_TENANT_DATABASE_URL`.
- Оба новых migration env fail-closed и не используют fallback на `CRYSTAL_DATABASE_URL`. Таблицы версии Alembic имеют независимые имена.
- Прежняя `migrations/` chain остаётся legacy-контуром для существующей общей БД. Autogenerate в ней отключён, чтобы новое раздельное ORM metadata не предложило удалить legacy cross-database FK до отдельного cutover.

**Границы готовности:** Core baseline revision `core_0001` создана на TDM-4, но не применялась. Tenant baseline revision и Core Outbox ещё не созданы. До включения `CRYSTAL_CORE_DATABASE_URL` текущее приложение продолжает работать через legacy `CRYSTAL_DATABASE_URL`. Никакие миграции и подключения к БД не запускались, данные не перемещались.


## 19. Реализация TDM-2 — Registry, SecretProvider и Tenant Engine pool

В Platform Core добавлен первый runtime-слой управления размещением Tenant DB:

- `DatabaseCluster` хранит непубличные параметры PostgreSQL cluster: host, port, SSL mode и активность. Пароли и connection URLs в таблицу не записываются.
- `TenantDatabasePlacement` связывает Organization с cluster и opaque database name; хранит только `secret_ref`, `credential_version`, `placement_version` и lifecycle status. В Core Registry разрешено только одно текущее placement на tenant.
- `get_ready_tenant_placement()` возвращает размещение только при статусе `ready` и активном cluster; отсутствие готового размещения приводит к fail-closed ошибке.
- `SecretProvider` — асинхронный порт. `EnvironmentSecretProvider` разрешён только в local/test, читает JSON credentials по валидированному имени переменной окружения и запрещён в staging/production. Production требует отдельный managed Secret Manager adapter.
- `build_tenant_database_url()` строит SQLAlchemy URL из cluster, placement и credentials; пароль не сохраняется в Registry и скрывается из repr.
- `TenantDatabaseResolver` читает placement через Core session, освобождает Core connection до обращения к SecretProvider и возвращает tenant session factory только после проверки совпадения TenantContext и placement.
- `TenantEnginePoolManager` реализует bounded LRU/TTL cache: defaults 8 engines на процесс, `pool_size=1`, `max_overflow=1`, timeout 5s, recycle 1800s, idle TTL 300s, `pool_pre_ping`. Ключ включает tenant, cluster, database и placement/credential versions; смена версии инвалидирует старый pool. Предусмотрены `evict_idle`, `invalidate_tenant` и `dispose`.
- Добавлены отдельные `get_core_engine()` и `get_core_session_factory()` с `CRYSTAL_CORE_DATABASE_URL` и Core pool 5+5.
- В `Settings` добавлены конфигурируемые лимиты Tenant Engine pool.
- Добавлены unit tests для secret provider, URL masking, повторного использования/инвалидации pool и несовпадающего TenantContext.

**Ограничения этапа:** Resolver подключён к FastAPI lifespan и Tenant session dependency в рамках TDM-3; Event Worker ещё работает только с legacy session factory и не допускается к запуску при включённом Core routing. Core baseline `core_0001` создана, но не применялась; Tenant baseline отсутствует. Production SecretProvider отсутствует. Tenant DB provisioning worker добавлен в TDM-4, но заблокирован до Tenant baseline. Тесты не запускались, Core/Tenant DB не подключались, никакие миграции не применялись.


## 20. Реализация TDM-3 — разделение API и транзакций Core/Tenant

### 20.1. Runtime session boundaries

В \`backend/app/core/database.py\` добавлены независимые \`get_core_engine()\` и \`get_core_session_factory()\` с отдельным pool для Platform Core. \`get_core_db_session()\` открывает Core \`AsyncSession\`; legacy \`get_db_session()\` сохранён только для совместимости до завершения cutover.

В \`backend/app/platform_core/database_registry/runtime.py\` собрана композиция Tenant Database Resolver. \`app/main.py\` создаёт resolver в lifespan только при наличии \`CRYSTAL_CORE_DATABASE_URL\`; он хранится в \`app.state.tenant_database_resolver\` и освобождает Engine pool при завершении приложения.

\`CRYSTAL_CORE_DATABASE_URL\` включает отдельную маршрутизацию. При отсутствии Core URL действует только явный legacy-режим: Core session factory временно использует \`CRYSTAL_DATABASE_URL\`, а Tenant dependency открывает legacy session. При включённом Core URL отсутствие resolver или ready placement приводит к HTTP 503; автоматического fallback на общую БД нет.

### 20.2. Порядок API-запроса

Новые dependencies в \`backend/app/api/v1/deps.py\` разделяют операции:

1. \`get_core_current_user()\` проверяет access token и загружает User через короткую Core-сессию. ORM-объект отсоединяется; соединение освобождается до следующего этапа.
2. \`get_core_verified_tenant_context()\` отдельной короткой Core-сессией проверяет активные Membership и Organization, формирует \`TenantContext\` и освобождает Core connection.
3. \`get_tenant_db_session()\` по подтверждённому TenantContext получает factory через resolver и открывает отдельную Tenant-сессию.
4. \`require_core_permission()\` проверяет permission по роли из Core context.
5. \`require_core_product()\` проверяет состояние продукта в Tenant DB через ту же Tenant-сессию, которую получает endpoint.

Core-сессия не удерживается во время Tenant-запросов. Core и Tenant \`AsyncSession\` не переиспользуются между собой. Tenant dependency откатывает транзакцию при исключении; commit остаётся ответственностью application/service операции. Распределённая атомарная транзакция между двумя БД не имитируется.

### 20.3. Переведённые API-контуры

На Core verification + Tenant session переведены endpoints:

- CRM: Activities, Companies, Contacts, Deals, Leads, Pipelines.
- Tasks и Task Templates.
- Warehouse.
- Relationships.
- Tenant Product Registry operations.
- Tenant Audit API.

Auth API использует Core session для login, refresh, logout, \`/me\`, profile, avatar и presence. Для legacy-режима сохранён Tenant Audit recorder; при отдельном Core URL используется \`PlatformIdentityAuditRecorder\`.

Organization read endpoints (members, member avatar, current organization) работают через Core session. Registration и Membership deactivation пока не переводятся на split runtime: их текущая реализация затрагивает Core Identity и Tenant-local provisioning/assignment данные в одной сессии. Для них добавлен \`get_legacy_db_session()\`, который возвращает HTTP 503 при включённом Core URL, чтобы не выполнять частичную запись в legacy DB.

### 20.4. Core Identity contracts для Tenant-сервисов

В \`backend/app/platform_core/identity/directory.py\` добавлены короткоживущие Core contracts:
- \`get_user_names()\` / \`get_user_name()\` — пакетное получение отображаемых имён без JOIN из Tenant DB, с обязательной привязкой к Membership текущего tenant (включая деактивированные членства для исторических назначений);
- \`ensure_active_members()\` / \`ensure_active_member()\` — проверка активного Membership и User через Core DB.

Deals, Tasks и Activities больше не используют Core \`User\` в Tenant SQL JOIN. Проверка назначаемых участников выполняется отдельной Core-сессией. Сортировка задач по owner/creator name сохраняется через полученный Core список имён и локальный CASE по UUID. \`TenantContext.user_name\` используется для snapshot имени автора перехода сделки.

\`MembershipDeactivationNotice\` и \`MembershipDeactivationAssignment\` остаются tenant-owned. Их текущий lifecycle service пока использует Core Membership вместе с Tenant данными и поэтому недоступен при включённом Core URL; его перевод требует отдельного cross-DB workflow с Core Outbox.

### 20.5. Audit и lifecycle gates

Добавлена Core ORM-модель \`PlatformAuditLog\` (\`backend/app/platform_core/audit/models.py\`) и \`PlatformIdentityAuditRecorder\`; модель включена в \`app/db/metadata.py\`. На TDM-4 создана Core baseline revision \`core_0001\`, включающая Platform Audit; она ещё не применялась.

Event Worker пока использует legacy session factory. \`app/main.py\` запрещает запуск приложения с Core routing, пока \`event_worker_enabled=true\`; worker routing относится к следующему этапу. Production SecretProvider adapter также ещё не реализован: текущий \`EnvironmentSecretProvider\` разрешён только в local/test, поэтому resolver fail-closed в staging/production.

### 20.6. Текущий статус и ограничения

- API-код разделён на Core identity/authorization reads и Tenant business transactions; legacy dependencies оставлены только как compatibility path.
- \`CRYSTAL_CORE_DATABASE_URL\` нельзя включать до применения Core baseline, создания и применения Tenant baseline, заполнения Database Registry placements и настройки production SecretProvider.
- Registration, Membership deactivation и Event Worker остаются отдельными незавершёнными cross-DB workflows.
- Никакие БД не подключались, миграции не запускались, данные не перемещались.
- Тестовый fixture `backend/tests/conftest.py` принудительно очищает `CRYSTAL_CORE_DATABASE_URL`, остаётся на изолированной `crystal_crm_test` и закрывает оба Engine pool. Тесты, линтеры, type checks, Python-команды и сборки не запускались по действующему ограничению на процессы.
- Graphify использован для поиска зависимостей Core User/Membership в Tenant services. Его индекс соответствует commit \`449f932fa1a7e8b8088109eef2f73903aeadf84c\` и не отражает текущие локальные правки; после изменений локальные исходники проверены чтением. Reindex/commit не выполнялся.

TDM-3 остаётся \`[~]\` до миграций, интеграционных проверок и перевода registration, membership lifecycle и worker на согласованные межбазовые workflows.

## 21. Реализация TDM-4 — provisioning и migration orchestration

### 21.1. Core baseline

Создана первая Core baseline revision:

- migrations_core/versions/0001_platform_core_baseline.py;
- revision ID: core_0001;
- независимая таблица состояния Alembic: alembic_version_core;
- включены Identity (organizations, users, auth_sessions, memberships), Database Registry (database_clusters, tenant_database_placements), Platform Audit (platform_audit_log) и durable TDM operation ledger (tenant_database_operations).

Baseline является отдельной миграцией для пустой Core DB. Она не применялась и не предназначена для запуска на legacy crystal_crm.

### 21.2. Durable TDM operations

В app/platform_core/database_registry/models.py добавлена Core-модель TenantDatabaseOperation. В ней хранятся idempotency key, tenant/placement, тип операции, JSON payload/result, attempts, lease owner/expiry, retry schedule, correlation ID и безопасный error code/message.

app/platform_core/database_registry/operations.py реализует:
- идемпотентную постановку операции с проверкой повторного ключа;
- конкурентный claim через FOR UPDATE SKIP LOCKED;
- повторное получение просроченной lease;
- heartbeat;
- success/failure transitions;
- exponential backoff и немедленный terminal failure для non-retryable ошибок.

Операционные записи не содержат connection URL или credentials.

### 21.3. Tenant provisioning worker

Добавлены provisioner.py и worker.py, composition root — database_registry/runtime.py.

Worker:
- запускается только при CRYSTAL_TDM_WORKER_ENABLED=true;
- требует CRYSTAL_CORE_DATABASE_URL и доступную Core schema;
- поддерживает на этом этапе только provision;
- claim-ит операции в Core DB, обрабатывает их вне Core-транзакции и фиксирует результат отдельной Core-транзакцией;
- использует lease heartbeat, безопасные ошибки и retry/backoff;
- выключен по умолчанию и не запускается в staging/production без managed Provisioning SecretProvider.

### 21.4. Provisioning security и tenant identity marker

DatabaseCluster теперь хранит provisioning_secret_ref; TenantDatabasePlacement — отдельный migration_secret_ref и существующий runtime secret_ref.

Provisioner требует три разные роли:
1. provisioning role — создание PostgreSQL database;
2. migration role — владелец новой database и выполнение Alembic;
3. runtime role — только CRUD-доступ к бизнес-таблицам.

Создание database защищено PostgreSQL advisory lock и повторной проверкой владельца. Имена баз проверяются по безопасному формату и экранируются dialect identifier preparer. После миграции назначаются runtime grants; runtime role не получает права изменять tenant_database_identity.

Добавлена Tenant ORM-модель TenantDatabaseIdentity — неизменяемый marker с tenant ID, placement ID и database instance ID. Provisioner создаёт его идемпотентно либо отклоняет несовпадающий marker. Модель и таблица включены в Tenant baseline revision tenant_0001.

### 21.5. Migration orchestration

- Core и Tenant Alembic env используют разные fail-closed URL и независимые version tables.
- В обе online migration chains добавлен transaction-scoped PostgreSQL advisory lock, сериализующий миграции одной физической базы.
- Tenant migration runner запускает Alembic отдельным subprocess с CRYSTAL_TENANT_DATABASE_URL; legacy и Core DB URLs удаляются из child environment. Timeout/cancellation завершают migration subprocess. stdout/stderr не копируются в operation ledger или API errors.
- Добавлен ProductMigrationManifest validator и release declarations с SHA-256 checksum для CRM, Tasks и Warehouse; проверяются revision availability, source path, checksum и dependency order.
- Tenant baseline `tenant_0001` включает 14 общих Tenant-таблиц; product revisions включают CRM — 11 таблиц (`crm_0001`), Tasks — 6 (`tasks_0001`), Warehouse — 2 (`warehouse_0001`). Все 33 актуальные Tenant ORM-таблицы распределены между четырьмя revisions.
- Tenant baseline и product revisions оформлены отдельными explicit Alembic snapshots с явным описанием всех колонок, типов, defaults, constraints, FK и индексов; runtime metadata reflection и `TenantBase.metadata.create_all()` не используются.
- Tenant revision graph имеет общий baseline и отдельные product heads. CRM зависит от baseline; Tasks и Warehouse зависят от CRM. Warehouse остаётся optional и не применяется при provisioning.
- Статическая сверка исходников подтвердила совпадение 33 Tenant table names и column sets; для Core baseline совпали все 8 Core tables и column sets. Проверены наборы check/FK/unique constraints и индексов; FK, объявленные в ORM как column-level `ForeignKey`, в migration snapshot представлены эквивалентными именованными `ForeignKeyConstraint`.
- Provisioner применяет только `tenant_0001`, а не неоднозначный `head`; это не устанавливает optional products автоматически. Проверка schema revision поддерживает несколько строк в Alembic version table.

**Оставшиеся блокировки:** product manifest validator подготовлен, но его вызов ещё не включён в product installation/upgrade workflow; миграционные product revisions пока не применялись и не проверялись на отдельной Tenant DB. Production SecretProvider adapter отсутствует. Другие TDM operation types (migrate/validate/backup/restore/move/decommission) пока не обрабатываются worker.

### 21.6. Текущий статус

TDM-4 — [~]. Core baseline core_0001, Tenant baseline tenant_0001 и product revisions crm_0001/tasks_0001/warehouse_0001 подготовлены как явные migration snapshots; release-bound ProductMigrationManifest declarations содержат SHA-256 checksums и зависимости. Статическая сверка подтвердила состав 8 Core и 33 Tenant ORM-таблиц, column sets и структуру продуктовых revision dependencies; все три product checksums совпадают с файлами. Provisioning применяет только Tenant baseline, продуктовые revisions устанавливаются отдельно. Manifest validator пока не подключён к product installation workflow; production SecretProvider и остальные TDM operation handlers отсутствуют. Миграции не применялись, Core/Tenant DB не подключались, Tenant DB не создавались и данные не перемещались. Тесты, линтеры, type checks и сборки не запускались. Следующий шаг TDM-4 — подключить проверенный manifest к product installation/upgrade workflow, затем подготовить managed SecretProvider и согласованный migration worker для остальных operation types. Отдельная проверка на изолированной тестовой базе выполняется только после разрешения.
