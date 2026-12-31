# Техническая спецификация универсальных межпродуктовых связей Crystal Platform

**Версия:** 0.3
**Дата:** 28.12.2026
**Статус:** техническая модель версии 0.3; служба отношений (Relationship Service — компонент управления связями объектов разных продуктов), типизированные поставщики отношений CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks, жизненный цикл отношений, архивирование/восстановление, история и хранение исторических записей реализованы. Реестр продуктов (Product Registry — центральный каталог доступных продуктов) штатно регистрирует CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами), Tasks и WMS (Warehouse Management System — система управления складом). WMS (Warehouse Management System — система управления складом) версии 1.1.0 включает количественный учёт, складские документы, проведение, сторно, движения, остатки, резервы и пользовательские экраны; основные сценарии проверены в браузере 31.12.2026. Эксплуатационная приёмка WMS (Warehouse Management System — система управления складом) остаётся незавершённой в P1.4. Центральная очередь Outbox/Inbox имеет два реальных обработчика; продуктовые обработчики событий ещё не подключены. Актуальный статус и очередность приведены в едином плане Crystal Platform.
**Основание:** утверждённая архитектура Crystal Platform и прямое чтение локальных моделей, сервисов, API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и миграций.

> Спецификация описывает целевую модель и фиксирует фактический статус. Миграции 0024–0030 первоначально проверялись на изолированной crystal_crm_test. Read-only проверка основной crystal_crm на 28.12.2026 показала revision 0034_warehouse_product_entities (head); миграцию 0034 применил пользователь. В рамках актуализации документа база не изменялась.

## 1. Архитектурное решение

Crystal использует **гибридную систему межпродуктовых отношений**:

1. Обязательные и фиксированные доменные связи остаются в моделях продуктов с типизированными FK (Foreign Key — внешний ключ, связывающий записи таблиц) и специализированными link-таблицами.
2. Они подключаются к общему API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) отношений через адаптеры (Relationship Providers), без копирования данных в универсальное хранилище.
3. Дополнительные, динамические и расширяемые отношения между объектами разных продуктов хранятся в общей таблице `product_relationships`.
4. Семантика отношений объявляется доверенными продуктовыми manifest/registry definitions. Клиент не может самостоятельно придумать `relation_code` или endpoint type.
5. Организация включает только доступные ей продукты и разрешённые взаимодействия. Отсутствие явного разрешения трактуется как запрет.
6. Все операции проходят tenant scope, проверку прав на отношение и повторную проверку доступа к каждому endpoint через продукт-владелец.
7. Изменения отношений и бизнес-события, для которых определён публичный контракт, фиксируются через Transactional Outbox (надёжная запись события в той же транзакции базы данных, что и бизнес-изменение) и передаются потребителям после фиксации транзакции.

**Универсальная таблица не заменяет все FK (Foreign Key — внешний ключ, связывающий записи таблиц).** Она предназначена только для гибких дополнительных связей.

## 2. Подтверждённая исходная реализация

### 2.1 Task и Deal

Файл `backend/app/modules/tasks/models.py`:

- `Task.deal_id` — nullable UUID (Universally Unique Identifier — универсальный уникальный идентификатор);
- составной FK (Foreign Key — внешний ключ, связывающий записи таблиц) `(tenant_id, deal_id) → deals(tenant_id, id)`;
- `ON DELETE SET NULL (deal_id)`;
- индекс `ix_tasks_tenant_id_deal_id`;
- аналогичные фиксированные ссылки существуют на Company, Contact, Lead и Project.

Файл `backend/app/modules/tasks/service.py`:

- `_validate_refs()` обращается к внутренним сервисам Deals, Companies, Contacts и Leads;
- `_row_statement()` напрямую JOIN-ит внутренние ORM-модели (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) этих продуктов;
- `create_task()` и `update_task()` фиксируют изменения через `session.commit()`;
- `list_tasks()` поддерживает фильтр `deal_id`.

Файл `backend/app/api/v1/endpoints/tasks.py`:

- `GET /tasks?deal_id={id}` уже обеспечивает чтение задач по сделке;
- Task API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) проверяет `task.view/manage/delete`.

Файл `backend/app/modules/deals/models.py`:

- Deal имеет фиксированные nullable FK (Foreign Key — внешний ключ, связывающий записи таблиц) на Company, Contact, Lead;
- Deal API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) отдельно проверяет `deal.view/manage/delete`.

**Следствие:** Task ↔ Deal уже существует как доменная связь «контекст сделки задачи». Её нельзя повторно записывать в `product_relationships`.

### 2.2 Специализированная связь Contact ↔ Company

Файл `backend/app/modules/contacts/models.py`, модель `ContactCompanyLink`:

- отдельная таблица `contact_company_links`;
- два составных tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц);
- UNIQUE `(tenant_id, company_id, contact_id)`;
- индексы чтения с обеих сторон;
- необязательное поле `role`.

Она остаётся специализированной таблицей продукта CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) и подключается через Relationship Provider.

### 2.3 Проверка независимого продуктового provider — этап 8

В тестовом контуре добавлен отдельный WMS (Warehouse Management System — система управления складом) provider, не импортирующий ORM-модели (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) или Tasks:

- product code: `warehouse`;
- типы объектов: `warehouse` и `product`;
- generic definitions: `warehouse.warehouse_company`, `warehouse.warehouse_deal`, `warehouse.warehouse_contact`, `warehouse.product_deal`;
- provider и manifest регистрируются только в тестовом процессе и удаляются после теста;
- проверены tenant entitlement, install/activate, tenant policy, provider capabilities, двустороннее чтение, создание/удаление, архивирование и восстановление endpoint, PRESERVE_TOMBSTONE и восстановление generic-связи.

Это подтверждает расширяемость общего Relationship Service третьим продуктом на уровне provider-контракта. Этот абзац фиксирует состояние на момент исходной проверки этапа 8 и не описывает последующую реализацию WMS (Warehouse Management System — система управления складом). Позднее в локальном проекте появились постоянные ORM-модели (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) складов и товаров, миграция 0034, штатный manifest/providers, CRUD (Create, Read, Update, Delete — операции создания, чтения, изменения и удаления данных) API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и Vue-страницы. При этом полноценный складской учёт ещё не реализован: отсутствуют документы операций, движения, stock ledger и расчёт остатков. Актуальный статус WMS (Warehouse Management System — система управления складом) и дальнейшие задачи приведены в файле «№ 01 — План работ Crystal Platform — 2026-12-28».

### 2.4 Платформенные ограничения текущего кода

- `TenantContext` находится в `backend/app/core/tenant.py` и содержит `tenant_id`, `user_id`, `role_code`.
- `require_permission()` в `backend/app/api/v1/deps.py` проверяет роль через `has_permission()`.
- Список разрешений сейчас статически задан в `backend/app/modules/identity_access/permissions.py`.
- `audit_service.record()` добавляет AuditLog в текущую транзакцию и самостоятельно не выполняет commit.
- Бизнес-сервисы Tasks/Deals в ряде команд сами выполняют `session.commit()`. Это препятствует безопасной композиции нескольких продуктовых операций в одной общей транзакции.
- Миграции расположены в `backend/migrations/versions`. На момент исходного проектирования последней ревизией была `0023_membership_notices`; затем в локальном рабочем дереве создан файл `0024_product_relationships` с `down_revision = "0023_membership_notices"`.
- Миграция 0024 применена к `crystal_crm_test` в полном последовательном Pytest. Основная `crystal_crm` не проверялась и не изменялась; её текущая ревизия неизвестна.

Эти особенности учитываются в плане внедрения ниже.

## 3. Каталог отношений первой очереди

Коды стабильны и не зависят от названий SQL-таблиц (Structured Query Language — язык запросов к реляционным базам данных), URL (Uniform Resource Locator — адрес ресурса в сети) или UI (User Interface — пользовательский интерфейс).

### 3.1 Отношения, предоставляемые существующими typed providers

| Relation code | Source → Target | Кратность source → target | Физический источник истины |
|---|---|---|---|
| `tasks.task_deal_context` | `crm.deal → tasks.task` | Deal 0..N Tasks; Task 0..1 Deal | `tasks.deal_id` |
| `crm.deal_company` | `crm.deal → crm.company` | Deal 0..1 Company; Company 0..N Deals | `deals.company_id` |
| `crm.deal_contact` | `crm.deal → crm.contact` | Deal 0..1 Contact; Contact 0..N Deals | `deals.contact_id` |
| `crm.deal_lead` | `crm.deal → crm.lead` | Deal 0..1 Lead; Lead 0..N Deals | `deals.lead_id` |
| `tasks.task_company` | `tasks.task → crm.company` | Task 0..1 Company; Company 0..N Tasks | `tasks.company_id` |
| `tasks.task_contact` | `tasks.task → crm.contact` | Task 0..1 Contact; Contact 0..N Tasks | `tasks.contact_id` |
| `tasks.task_lead` | `tasks.task → crm.lead` | Task 0..1 Lead; Lead 0..N Tasks | `tasks.lead_id` |
| `crm.contact_company` | `crm.contact → crm.company` | Contact 0..N Companies; Company 0..N Contacts | `contact_company_links` |
| `crm.lead_company` | `crm.lead → crm.company` | Lead 0..1 Company; Company 0..N Leads | `leads.company_id` |
| `crm.lead_contact` | `crm.lead → crm.contact` | Lead 0..1 Contact; Contact 0..N Leads | `leads.contact_id` |

Примечания:

- Код `tasks.task_deal_context` принадлежит продукту Tasks, поскольку поле и правила связи находятся в модели Task.
- Обратная навигация не создаёт вторую запись. Для сделки она возвращает задачи, у которых `Task.deal_id = Deal.id`.
- `crm.contact_company` использует существующую таблицу `contact_company_links` и её уникальность. Нельзя дублировать её строки в `product_relationships`.
- Для FK-backed (Foreign Key — внешний ключ, связывающий записи таблиц) typed relations отдельное время назначения FK (Foreign Key — внешний ключ, связывающий записи таблиц) пока не хранится: API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) использует `created_at` исходной доменной записи как доступную временную отметку. Для `ContactCompanyLink` используется точный `created_at` link-записи. Точная история переназначения FK (Foreign Key — внешний ключ, связывающий записи таблиц) требует отдельного audit/history/event контракта и не должна имитироваться generic relationship row.
- Фиксированные ссылки Deal/Task не следует автоматически показывать как универсальные отношения, если пользователь не имеет права читать соответствующий endpoint.
- В первом вертикальном сценарии обязательно реализуются двустороннее чтение и контекстная навигация Deal ↔ Task через provider.

### 3.2 Гибкие отношения, использующие общее хранилище

Для первой версии общего хранилища вводится один реальный тип дополнительной связи:

| Relation code | Source → Target | Кратность | Назначение |
|---|---|---|---|
| `tasks.task_related_to_deal` | `tasks.task → crm.deal` | N:M | Дополнительная ассоциативная связь задачи со сделкой, не заменяющая основную сделку-контекст в `Task.deal_id`. |

Это различие принципиально:

- `task_deal_context` — одна основная сделка-контекст задачи, хранится в typed FK (Foreign Key — внешний ключ, связывающий записи таблиц);
- `task_related_to_deal` — любое дополнительное число ассоциаций, хранится в `product_relationships`.

Так мы проверяем гибкий механизм на существующих продуктах, не меняя смысл текущей модели.

### 3.3 Проверка на будущих продуктах

Следующие определения являются примерами расширения, а не утверждением, что продукты уже реализованы:

| Relation code | Source → Target | Предлагаемая кратность |
|---|---|---|
| `crm.deal_fulfilled_by_warehouse_order` | `crm.deal → warehouse.stock_order` | Deal 0..N Orders; Order 0..1 Deal |
| `tasks.task_references_document` | `tasks.task → documents.document` | N:M |
| `warehouse.order_produced_by_job` | `warehouse.stock_order → manufacturing.job` | Order 0..N Jobs; Job 0..1 Order |

Эти типы регистрируются только после появления соответствующих продуктов и их публичных контрактов.

## 4. Entity Reference

### 4.1 Внутренний контракт

Каноническая идентичность сущности:

`(tenant_id, product_code, entity_type, entity_id)`

Поля:

| Поле | Тип | Правило |
|---|---|---|
| `tenant_id` | UUID (Universally Unique Identifier — универсальный уникальный идентификатор) | Берётся только из подтверждённого TenantContext; не доверять значению клиента |
| `product_code` | string, 1..64 | Стабильный код продукта, например `crm`, `tasks`, `warehouse` |
| `entity_type` | string, 1..64 | Стабильный код типа, например `deal`, `task`, `stock_order` |
| `entity_id` | UUID (Universally Unique Identifier — универсальный уникальный идентификатор) | Идентификатор записи продукта |
| `contract_version` | integer | Версия публичного resolver/preview контракта; не часть идентичности |

### 4.2 Публичный DTO (Data Transfer Object — структура передачи данных между компонентами)

Клиент передаёт только:

```json
{
  "product_code": "crm",
  "entity_type": "deal",
  "entity_id": "UUID"
}
```

`tenant_id` не принимается из тела запроса. Он добавляется сервером из TenantContext. Это исключает возможность подменить организацию через Entity Reference.

### 4.3 Preview

Product Provider возвращает ограниченный DTO (Data Transfer Object — структура передачи данных между компонентами):

- `product_code`;
- `entity_type`;
- `entity_id` — только после успешной проверки права;
- `display_name`;
- `subtitle` — необязательное разрешённое поле;
- `route_key` — внутренний зарегистрированный ключ навигации, не произвольный URL (Uniform Resource Locator — адрес ресурса в сети);
- `contract_version`;
- `lifecycle_state`: active / archived / deleted / unavailable.

Preview не является бизнес-объектом и не даёт права на последующие операции. При открытии карточки продукт повторно проверяет права.

## 5. Relation Definition — контракт типа отношения

Определения поставляются доверенными продуктами через manifest/registry. В первом релизе произвольное создание relation types администраторами организации не допускается.

Обязательные поля определения:

| Поле | Назначение |
|---|---|
| `relation_code` | Глобально уникальный стабильный код |
| `definition_version` | Целое положительное число |
| `owner_product` | Продукт, отвечающий за семантику и provider |
| `source_product/type` | Разрешённый тип source endpoint |
| `target_product/type` | Разрешённый тип target endpoint |
| `direction` | directed или symmetric |
| `source_label` | Подпись отношения со стороны source |
| `target_label` | Обратная подпись со стороны target |
| `source_max` | Максимум связей для source; null означает без ограничения |
| `target_max` | Максимум связей для target; null означает без ограничения |
| `allow_duplicates` | Разрешены ли несколько экземпляров для одной пары |
| `allow_self_reference` | Разрешена ли ссылка объекта на самого себя |
| `metadata_schema` | Схема допустимых атрибутов отношения |
| `source_delete_policy` / `target_delete_policy` | Поведение при физическом удалении каждой стороны отношения: RESTRICT, PRESERVE_TOMBSTONE или DETACH |
| `read_permission` | Право продукта на просмотр отношений |
| `manage_permission` | Право на создание/изменение отношений |

### 5.1 Направленность

- Directed: source и target имеют разные семантические роли. Обратная сторона получает обратную подпись, но не становится отдельным отношением.
- Symmetric: порядок endpoints не имеет бизнес-смысла. Перед сохранением endpoints нормализуются по лексикографическому ключу `product_code/entity_type/entity_id`. Это исключает дублирование A↔B и B↔A.
- Для первой версии `task_related_to_deal` — directed. Source — Task, target — Deal. Обратный экран Deal показывает связанные Tasks, не меняя канонический порядок.

### 5.2 Кратность

- `source_max = 1` — один source может иметь максимум один target данного relation_code.
- `target_max = 1` — один target может иметь максимум один source данного relation_code.
- `null` — без ограничения.
- Кратность относится к активным отношениям (`deleted_at IS NULL`), включая архивированные отношения, если определение не задаёт отдельную политику восстановления.
- Проверка кратности выполняется транзакционно с блокировкой endpoint-слота, описанной в разделе 8.3.

## 6. Модель хранения PostgreSQL

### 6.1 `product_relationships`

Таблица предназначена только для гибких отношений категории C.

```sql
CREATE TABLE product_relationships (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL
        REFERENCES organizations(id) ON DELETE CASCADE,

    relation_code VARCHAR(100) NOT NULL,
    definition_version INTEGER NOT NULL CHECK (definition_version > 0),

    source_product VARCHAR(64) NOT NULL,
    source_type VARCHAR(64) NOT NULL,
    source_id UUID NOT NULL,

    target_product VARCHAR(64) NOT NULL,
    target_type VARCHAR(64) NOT NULL,
    target_id UUID NOT NULL,

    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    archived_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    archived_at TIMESTAMPTZ NULL,

    deleted_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    deleted_at TIMESTAMPTZ NULL,

    source_deleted_at TIMESTAMPTZ NULL,
    target_deleted_at TIMESTAMPTZ NULL,
    source_snapshot JSONB NULL,
    target_snapshot JSONB NULL,

    CONSTRAINT ck_product_relationships_source_product
        CHECK (length(trim(source_product)) > 0),
    CONSTRAINT ck_product_relationships_source_type
        CHECK (length(trim(source_type)) > 0),
    CONSTRAINT ck_product_relationships_target_product
        CHECK (length(trim(target_product)) > 0),
    CONSTRAINT ck_product_relationships_target_type
        CHECK (length(trim(target_type)) > 0),
    CONSTRAINT ck_product_relationships_relation_code
        CHECK (length(trim(relation_code)) > 0),
    CONSTRAINT ck_product_relationships_metadata_object
        CHECK (jsonb_typeof(metadata) = 'object'),
    CONSTRAINT ck_product_relationships_source_snapshot_object
        CHECK (source_snapshot IS NULL OR jsonb_typeof(source_snapshot) = 'object'),
    CONSTRAINT ck_product_relationships_target_snapshot_object
        CHECK (target_snapshot IS NULL OR jsonb_typeof(target_snapshot) = 'object')
);

CREATE UNIQUE INDEX uq_product_relationships_active_pair
ON product_relationships (
    tenant_id,
    relation_code,
    source_product,
    source_type,
    source_id,
    target_product,
    target_type,
    target_id
)
WHERE deleted_at IS NULL;

CREATE INDEX ix_product_relationships_source
ON product_relationships (
    tenant_id,
    source_product,
    source_type,
    source_id,
    relation_code
)
WHERE deleted_at IS NULL;

CREATE INDEX ix_product_relationships_target
ON product_relationships (
    tenant_id,
    target_product,
    target_type,
    target_id,
    relation_code
)
WHERE deleted_at IS NULL;

CREATE INDEX ix_product_relationships_tenant_created
ON product_relationships (tenant_id, created_at DESC);
```

Пояснения:

- В таблице нет FK (Foreign Key — внешний ключ, связывающий записи таблиц) на `source_id` и `target_id`: endpoints принадлежат разным продуктовым таблицам, которые нельзя связать одним обычным FK (Foreign Key — внешний ключ, связывающий записи таблиц).
- Tenant FK (Foreign Key — внешний ключ, связывающий записи таблиц) обязателен. Обе стороны отношения всегда принадлежат одной организации.
- `created_by`, `archived_by`, `deleted_by` — глобальные User ID (Identifier — идентификатор объекта или записи); удаление пользователя не уничтожает историю отношения.
- Архивация не освобождает уникальную пару. Soft delete освобождает пару для повторного создания.
- `source_snapshot/target_snapshot` заполняются только по allowlist при физическом удалении endpoint. Они не являются актуальными данными.
- JSONB (двоичный формат хранения структурированных данных JSON (JavaScript Object Notation — формат обмена структурированными данными) в PostgreSQL) используется только для ограниченных атрибутов отношения и минимальных исторических snapshots. Бизнес-данные endpoint в JSONB (двоичный формат хранения структурированных данных JSON (JavaScript Object Notation — формат обмена структурированными данными) в PostgreSQL) не копируются.
- Не добавлять `updated_by`, пока не появится реальная потребность в отдельной истории изменения metadata; изменения и так фиксируются аудитом.

### 6.2 `tenant_relationship_policies`

Организация отдельно разрешает или запрещает конкретный тип межпродуктового взаимодействия.

```sql
CREATE TABLE tenant_relationship_policies (
    tenant_id UUID NOT NULL
        REFERENCES organizations(id) ON DELETE CASCADE,
    relation_code VARCHAR(100) NOT NULL,
    is_enabled BOOLEAN NOT NULL DEFAULT FALSE,

    changed_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT pk_tenant_relationship_policies
        PRIMARY KEY (tenant_id, relation_code)
);

CREATE INDEX ix_tenant_relationship_policies_enabled
ON tenant_relationship_policies (tenant_id, is_enabled);
```

В первой реализации миграция 0024 создавала enabled-policy для `tasks.task_deal_context`. После подключения текущих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks typed providers миграция 0025 добавляет enabled-policy для всех typed relation codes: `tasks.task_deal_context`, `crm.deal_company`, `crm.deal_contact`, `crm.deal_lead`, `tasks.task_company`, `tasks.task_contact`, `tasks.task_lead`, `crm.contact_company`, `crm.lead_company`, `crm.lead_contact`. Добавление использует `ON CONFLICT DO NOTHING`, поэтому уже существующие настройки организаций не перезаписываются. Generic relation `tasks.task_related_to_deal` в seed не включается.

Для новых организаций полный набор typed policies создаётся в `backend/app/application/identity_access/register_organization.py` в той же транзакции регистрации на основании trusted typed definitions. После появления Product Registry начальные политики должны формироваться на основании установленных продуктов и их manifest.

Отсутствующая строка политики означает **DENY**. Создание или включение policy разрешается только администратору организации с платформенным разрешением управления интеграциями. Проверка policy не заменяет проверку установки обоих продуктов.

Generic-отношение `tasks.task_related_to_deal` по умолчанию выключено до явного включения владельцем/администратором. Так существующие typed-связи сохраняются, а дополнительные generic-типы взаимодействия не разрешаются автоматически.

Нужны операции управления policy: `GET /relationship-policies` и `PUT /relationship-policies/{relation_code}`. PUT доступен только с `relationship.policy_manage`; неизвестный relation_code отклоняется. Для текущей версии UI (User Interface — пользовательский интерфейс) может использовать API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) без отдельного интерфейса настроек, но включение generic-типа должно быть доступно владельцу/администратору.

В первой итерации `relation_code` проверяется по доверенному registry definitions в приложении. После появления полноценного Product Registry definitions могут синхронизироваться в платформенный каталог. Клиент не может регистрировать неизвестный relation_code.

### 6.3 Почему definitions пока не отдельная SQL-таблица (Structured Query Language — язык запросов к реляционным базам данных)

На текущем этапе продуктовые manifest и реестр продуктов ещё не реализованы. Вводить независимую таблицу каталога типов до появления владельца, механизма публикации и версионирования manifest означало бы создать второй источник истины.

В первой реализации:
- определения находятся в доверенном registry кода;
- каждая запись отношения сохраняет `definition_version`;
- неизвестные и выключенные определения отклоняются;
- удаление старого определения из registry запрещено, пока существуют отношения с его версией;
- при появлении Product Registry каталог переносится в его управляемую проекцию отдельной миграцией.

### 6.4 Индексы и кратность

UNIQUE индекс защищает от дублирования пары. Для динамической кратности `source_max/target_max` одного статического UNIQUE недостаточно.

Поэтому:
- перед созданием сервис берёт PostgreSQL transaction-level advisory lock для каждого endpoint, сторона которого имеет `max = 1`;
- ключ строится из `tenant_id + relation_code + side + product + type + entity_id`;
- при нескольких lock ключи сортируются лексикографически до захвата, чтобы избежать deadlock;
- после захвата блокировок выполняется COUNT активных отношений и проверка лимита;
- INSERT и commit выполняются в той же транзакции;
- уникальный индекс остаётся последней защитой от дублей.

Коллизия хеша advisory lock может только избыточно сериализовать две операции; она не должна ослаблять целостность. Все команды записи должны проходить через сервис. Прямые INSERT в таблицу из других продуктов запрещены.

## 7. Relationship Provider и публичные контракты

Общий Relationship Application Service не импортирует ORM-модели (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) и внутренние сервисы чужих продуктов.

Каждый продукт регистрирует provider для своих типов сущностей. Минимальный интерфейс поведения:

| Операция | Назначение |
|---|---|
| `supports(reference)` | Проверка, что provider обслуживает product/type |
| `get_preview(reference, context)` | Возвращает безопасный preview после проверки доступа |
| `ensure_exists(reference, context)` | Проверяет наличие endpoint в текущем tenant |
| `authorize(reference, operation, context)` | Проверяет право на чтение/изменение endpoint |
| `lock(reference, session)` | При необходимости блокирует endpoint для конкурентного lifecycle |
| `before_delete(reference, context)` | Проверяет RESTRICT policy и формирует snapshot |
| `on_lifecycle_event(event)` | Обрабатывает archive/delete/restore |

Provider не возвращает ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) entity наружу общего application слоя. Он возвращает DTO (Data Transfer Object — структура передачи данных между компонентами) и выполняет доменные команды через публичные операции владельца.

### 7.1 Typed Relationship Provider

Для существующих связей provider работает поверх текущего источника истины:

- Task ↔ Deal — запрос по `Task.deal_id`;
- Deal ↔ Company/Contact/Lead — запрос по существующим колонкам Deal;
- Task ↔ Company/Contact/Lead — запрос по существующим колонкам Task;
- Company ↔ Contact — запрос по `ContactCompanyLink`.

Переход на provider не требует миграции таблиц. Прямые импорты внутренних ORM-моделей (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) из `tasks/service.py` постепенно заменяются публичными контрактами продуктов. Это отдельный рефакторинг границ модулей, не часть первой миграции общей таблицы.

### 7.2 Generic Relationship Provider

Для гибких отношений provider разрешает endpoint, проверяет права, возвращает preview и применяет политику relation definition. Само отношение хранится в `product_relationships`.

## 8. Авторизация и транзакционные правила

### 8.1 Проверки для чтения

Порядок проверок:

1. Подтверждённая аутентификация и активное Membership.
2. TenantContext — единственный источник tenant_id.
3. Продукты source и target доступны организации через Product Availability port.
4. Policy `tenant_relationship_policies` разрешает relation_code.
5. Пользователь имеет право просматривать этот тип отношений.
6. Provider source/target проверяет существование и право читать соответствующий объект.
7. Preview строится по allowlist полей.
8. Навигация открывает только зарегистрированный route_key; конечная карточка повторно проверяет права.

Если пользователь имеет доступ к Task, но не имеет доступа к Deal, API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) не возвращает закрытые поля Deal. По умолчанию отношение с недоступным endpoint исключается из списка. Если конкретный сценарий требует показывать сам факт скрытой связи, это должно быть отдельно разрешено relation definition; скрытый endpoint ID (Identifier — идентификатор объекта или записи) и preview всё равно не раскрываются.

### 8.2 Проверки для создания

Создание требует одновременно:

- платформенного права `relationship.manage`;
- права manage у продукта-владельца отношения;
- права manage на оба endpoint по их продуктовым правилам;
- установленности обоих продуктов;
- включённой tenant policy;
- валидного relation definition и совместимых product/type;
- существования обоих endpoints в том же tenant;
- прохождения кратности, duplicate и lifecycle policy.

Наличие Entity Reference не означает разрешение на создание связи.

### 8.3 Транзакционная граница

**Текущая проблема:** `tasks.service.create_task()`, `update_task()` и ряд методов Deals выполняют `session.commit()` внутри продуктовых сервисов. Для атомарной межпродуктовой операции это неудобно.

Целевое правило:

- HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) endpoint не управляет транзакционными деталями;
- Application Use Case / command handler открывает и завершает транзакцию;
- продуктовые domain/application services выполняют операции через переданную AsyncSession, используют `flush()`, но не делают самостоятельный commit;
- audit record, relationship row и outbox event добавляются в ту же сессию;
- один commit фиксирует весь use case; исключение приводит к rollback;
- read services не выполняют commit.

Внедрять это правило следует постепенно. Сначала выделить команды Tasks/Deals в транзакционно-композируемые use cases, сохранить текущий HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) контракт и тесты. Нельзя оборачивать существующий сервис в `session.begin()`, пока он самостоятельно делает commit: это создаст конфликт транзакционных границ.

### 8.4 Создание generic relationship — последовательность

В одной транзакции:

1. Получить TenantContext.
2. Найти relation definition в trusted registry.
3. Проверить Product Availability и tenant policy.
4. Проверить права на отношение и оба endpoint.
5. Нормализовать endpoints, если relation symmetric.
6. Получить advisory locks для сторон с максимальной кратностью 1 в детерминированном порядке.
7. Повторно проверить существование endpoints через providers.
8. Проверить lifecycle и кратность.
9. Проверить уникальность пары (дополнительно защищается индексом).
10. Вставить `product_relationships`.
11. Добавить AuditLog и Outbox event в ту же транзакцию.
12. Commit.
13. Сформировать response через preview providers после commit либо в пределах той же read-consistent операции.

### 8.5 Удаление отношения

Удаление пользователем — soft delete:
- заполнить `deleted_at`, `deleted_by`;
- записать audit action;
- добавить outbox event;
- commit одной транзакцией.

Физическое удаление строки допускается только retention/purge-процессом после окончания срока хранения и при отсутствии требований к истории.

## 9. Lifecycle endpoints и отключение продуктов

Различаются события:

| Событие | Поведение |
|---|---|
| Связь удалена пользователем | Soft delete отношения; endpoints остаются |
| Endpoint архивирован | Отношение сохраняется; preview помечает endpoint archived; создание новых отношений регулирует definition |
| Endpoint физически удалён | Provider до удаления проверяет lifecycle policy, формирует безопасный snapshot и фиксирует endpoint_deleted |
| Продукт отключён организацией | Отношения и данные сохраняются; endpoint становится unavailable для новых операций; история не удаляется |
| Продукт подключён повторно | Resolver снова находит ту же сущность по прежней идентичности |

Для каждой стороны relation definition задаётся отдельная политика удаления endpoint: `source_delete_policy` и `target_delete_policy`.

- **RESTRICT** — удаление endpoint запрещено, пока существуют активные отношения.
- **PRESERVE_TOMBSTONE** — generic-отношение сохраняется, соответствующая сторона помечается удалённой, записывается минимальный snapshot.
- **DETACH** — активная связь завершается, но её историческая запись сохраняется.

Политика задаётся явно для каждой стороны. Глобального CASCADE между продуктами нет. Для текущих typed FK (Foreign Key — внешний ключ, связывающий записи таблиц)/link relations используется DETACH, соответствующий существующей семантике `ON DELETE SET NULL/CASCADE`; до удаления provider сохраняет lifecycle event. Для текущего generic relation `tasks.task_related_to_deal` используется PRESERVE_TOMBSTONE с обеих сторон.

Отключение продукта не эквивалентно удалению сущностей и не вызывает изменение `product_relationships`. API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) лишь перестаёт выполнять live resolve и возвращает состояние unavailable без раскрытия данных.

## 10. API-контракт (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)

Точные URL (Uniform Resource Locator — адрес ресурса в сети) ниже фиксируются как целевой API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) v1. Tenant передаётся существующим заголовком `X-Tenant-ID`, который проверяется middleware/dependencies; в DTO (Data Transfer Object — структура передачи данных между компонентами) tenant_id отсутствует.

### 10.1 Получить отношения endpoint

`GET /relationships`

Возвращает единый список отношений из двух источников:
- typed providers, которые читают существующие FK (Foreign Key — внешний ключ, связывающий записи таблиц)/link-таблицы без копирования данных;
- generic store `product_relationships`.

Для typed relationship поле `id` равно null, а `storage = typed`; удаление выполняется через доменную операцию продукта. Для generic relationship `id` содержит ID (Identifier — идентификатор объекта или записи) строки и `storage = generic`; удаление выполняется через soft-delete Relationship API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами).

Query:
- `product_code`;
- `entity_type`;
- `entity_id`;
- `relation_code` — необязательно;
- `direction=outgoing|incoming|both`, default `both`;
- `limit` 1..100;
- `offset` >= 0.

Endpoint должен быть указан целиком; нельзя искать только по UUID (Universally Unique Identifier — универсальный уникальный идентификатор).

### 10.2 Создать отношение

`POST /relationships`

```json
{
  "relation_code": "tasks.task_related_to_deal",
  "source": {
    "product_code": "tasks",
    "entity_type": "task",
    "entity_id": "UUID"
  },
  "target": {
    "product_code": "crm",
    "entity_type": "deal",
    "entity_id": "UUID"
  },
  "metadata": {}
}
```

Ответ: `201 Created` и RelationshipResponse.

### 10.3 Удалить отношение

`DELETE /relationships/{relationship_id}`

Soft delete. Повторное удаление не должно приводить к раскрытию информации о чужом tenant. Ответ — `204 No Content`.

### 10.4 Каталог доступных типов

`GET /relationship-definitions?product_code=tasks&entity_type=task`

Возвращает только определения:
- совместимые с данным endpoint type;
- доступные установленным продуктам организации;
- разрешённые tenant policy;
- доступные текущему пользователю.

### 10.5 Управление политиками организации

- `GET /relationship-policies` — список опубликованных типов отношений и текущих состояний policy.
- `PUT /relationship-policies/{relation_code}` — `{ "is_enabled": true|false }`.

Обе операции ограничены tenant scope. PUT требует `relationship.policy_manage`, проверяет, что relation definition опубликован и оба продукта доступны организации. Нельзя включить тип отношения, если один из продуктов не установлен.

### 10.6 DTO (Data Transfer Object — структура передачи данных между компонентами) ответа

```json
{
  "id": "UUID",
  "relation_code": "tasks.task_related_to_deal",
  "storage": "generic",
  "definition_version": 1,
  "source": {
    "product_code": "tasks",
    "entity_type": "task",
    "entity_id": "UUID",
    "display_name": "Подготовить предложение",
    "route_key": "tasks.task.detail",
    "lifecycle_state": "active"
  },
  "target": {
    "product_code": "crm",
    "entity_type": "deal",
    "entity_id": "UUID",
    "display_name": "Поставка оборудования",
    "route_key": "crm.deal.detail",
    "lifecycle_state": "active"
  },
  "metadata": {},
  "created_at": "ISO-8601",
  "created_by": "UUID"
}
```

Не возвращать внутренние ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) поля, tenant_id, скрытые endpoint IDs, raw SQL (Structured Query Language — язык запросов к реляционным базам данных) table names или произвольные URLs.

## 11. Ошибки API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)

Стабильные коды ошибок:

| Код | HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) | Значение |
|---|---:|---|
| `relationship_definition_not_found` | 404 | Неизвестный/неопубликованный тип отношения |
| `relationship_not_available` | 409 | Продукт или взаимодействие недоступны организации |
| `relationship_policy_denied` | 403 | Организация отключила данный тип взаимодействия |
| `relationship_endpoint_not_found` | 404 | Endpoint отсутствует в tenant scope |
| `relationship_endpoint_forbidden` | 404 | Endpoint скрыт политикой безопасности; не раскрывать факт существования |
| `relationship_cardinality_exceeded` | 409 | Превышена допустимая кратность |
| `relationship_duplicate` | 409 | Такая активная связь уже существует |
| `relationship_lifecycle_restricted` | 409 | Операция запрещена lifecycle policy |
| `relationship_metadata_invalid` | 422 | Metadata не соответствует schema |
| `relationship_not_found` | 404 | Отношение не найдено в текущей организации |

Внешний ответ не должен различать отсутствие чужого endpoint и запрет доступа, если это позволяет перечислять объекты.

## 12. Transactional Outbox и события

### 12.1 Event envelope

Каждое событие содержит:

| Поле | Назначение |
|---|---|
| `event_id` | UUID (Universally Unique Identifier — универсальный уникальный идентификатор) события, ключ идемпотентности |
| `event_type` | Например `relationship.created` |
| `event_version` | Версия payload |
| `tenant_id` | Организация |
| `producer_product` | Продукт-инициатор |
| `aggregate_type` | Тип агрегата |
| `aggregate_id` | ID (Identifier — идентификатор объекта или записи) агрегата |
| `occurred_at` | Время бизнес-изменения |
| `correlation_id` | Сквозной идентификатор процесса |
| `causation_id` | Событие/команда, вызвавшие изменение |
| `payload` | Минимальные Entity Reference и изменённые атрибуты |

Не копировать целиком Deal/Task payload. Consumer при необходимости вызывает публичный контракт продукта-владельца.

### 12.2 Таблицы

Целевой Outbox:

```sql
CREATE TABLE platform_outbox_events (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    event_id UUID NOT NULL UNIQUE,
    event_type VARCHAR(160) NOT NULL,
    event_version INTEGER NOT NULL CHECK (event_version > 0),
    producer_product VARCHAR(64) NOT NULL,
    aggregate_type VARCHAR(64) NOT NULL,
    aggregate_id UUID NOT NULL,
    correlation_id UUID NULL,
    causation_id UUID NULL,
    payload JSONB NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    published_at TIMESTAMPTZ NULL,
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    locked_until TIMESTAMPTZ NULL,
    last_error TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_platform_outbox_payload_object
        CHECK (jsonb_typeof(payload) = 'object')
);

CREATE INDEX ix_platform_outbox_pending
ON platform_outbox_events (available_at, created_at)
WHERE published_at IS NULL;

CREATE INDEX ix_platform_outbox_aggregate
ON platform_outbox_events (tenant_id, aggregate_type, aggregate_id, occurred_at);
```

Целевая Inbox для идемпотентных consumers:

```sql
CREATE TABLE platform_inbox_events (
    id UUID PRIMARY KEY,
    consumer_code VARCHAR(100) NOT NULL,
    event_id UUID NOT NULL,
    tenant_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    status VARCHAR(20) NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at TIMESTAMPTZ NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NULL,
    CONSTRAINT uq_platform_inbox_consumer_event UNIQUE (consumer_code, event_id),
    CONSTRAINT ck_platform_inbox_status
        CHECK (status IN ('received', 'processing', 'processed', 'failed'))
);

CREATE INDEX ix_platform_inbox_pending
ON platform_inbox_events (consumer_code, status, received_at);
```

### 12.3 Доставка и надёжность

- Outbox row создаётся в той же транзакции, что и изменение сущности/отношения.
- Worker выбирает записи через `FOR UPDATE SKIP LOCKED`, ограниченными пакетами.
- Используется retry с exponential backoff и jitter; после лимита попыток событие переводится в контролируемое failed/dead-letter состояние, не удаляется.
- Доставка — at-least-once.
- Consumer фиксирует `(consumer_code, event_id)` до/в одной транзакции с обработкой, чтобы повторная доставка не дублировала бизнес-эффект.
- Повторная публикация и replay должны сохранять исходный event_id.
- AuditLog остаётся журналом действий; Outbox — механизмом доставки. Они не заменяют друг друга.

Первый релиз Relationship Service может работать синхронно внутри модульного монолита. Outbox вводится как отдельная платформа-инфраструктура до появления асинхронных межпродуктовых процессов. Не создавать «псевдо event bus» на базе AuditLog.

## 13. Порядок реализации и миграций

Миграции выполняются по согласованному implementation plan и применяются к постоянной базе только после отдельного разрешения. Цепочка исходного кода: `0023_membership_notices` → `0024_product_relationships` → `0025_typed_relationship_policies`. Миграции 0024 и 0025 применены последовательным Pytest только к изолированной `crystal_crm_test`; основная `crystal_crm` не изменялась.

Таблица ниже показывает фактическое состояние первоначально запланированных этапов. Актуальный порядок оставшихся работ приведён в `Instructions/№ 01 — План работ Crystal Platform — 2026-12-28.md`.

| Этап | Содержание | Текущее состояние |
|---|---|---|
| A | Транзакционная подготовка и границы application commands | Не завершён; существующие сервисы ещё имеют собственные commit |
| B | Definitions и provider contracts | Завершён для текущих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks typed links; providers используют публичные query-функции доменных сервисов |
| C | Generic-хранилище и миграции 0024/0025 | Реализовано; миграции применены и проверены только в `crystal_crm_test` |
| D | API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и первый вертикальный CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)↔Tasks сценарий | Реализован в локальном рабочем дереве; Vue-панель пока подключена к Deal и Task |
| E | Lifecycle, Outbox/Inbox и worker | Не реализован |
| F | Проверка расширяемости на третьем продукте | Не реализована |

### Этап A — транзакционная подготовка

1. Ввести application command boundary для композитных use cases.
2. Перевести изменяющие операции Tasks/Deals на правило «сервис делает flush, use case делает commit».
3. Сохранить публичные endpoint и response contracts.
4. Добавить тесты rollback/commit для одиночных и композитных команд.
5. Не менять существующие FK (Foreign Key — внешний ключ, связывающий записи таблиц).

### Этап B — registry и provider contracts

1. Создать интерфейсы EntityReference, EntityPreview, RelationshipDefinition и RelationshipProvider.
2. Зарегистрировать typed providers для Task↔Deal, Deal↔Company/Contact/Lead, Task↔Company/Contact/Lead и Company↔Contact.
3. Перевести межпродуктовые проверки Tasks с прямых внутренних импортов на публичные provider/application contracts.
4. Не допускать универсальному слою JOIN чужих таблиц.

### Этап C — гибкое хранилище

Миграция `0024_product_relationships`, следующая после 0023, создаёт:
- `product_relationships`;
- `tenant_relationship_policies`;
- ограничения, частичные индексы и FK (Foreign Key — внешний ключ, связывающий записи таблиц) на organizations/users.

Перед созданием миграции требовалось подтвердить Alembic head `0023_membership_notices`; это соответствие зафиксировано в созданном файле 0024 через `down_revision`. Перед её применением всё равно необходимо проверить текущую ревизию целевой базы. Downgrade запрещён при наличии любых строк product_relationships (включая soft-deleted) или изменённых tenant policies; seeded policy допускается удалить только если её значения не менялись относительно исходного набора.

ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных):
- модели в отдельном Platform module, например `backend/app/modules/relationships/models.py`;
- `tenant_id` явно scoped, не наследовать `TenantEntityMixin` без анализа, поскольку таблице нужны составные индексы и soft-delete semantics;
- JSONB (двоичный формат хранения структурированных данных JSON (JavaScript Object Notation — формат обмена структурированными данными) в PostgreSQL) только для metadata/snapshots;
- миграция должна быть обратима только до появления данных; после появления отношений downgrade с потерей истории запрещается (аналогично защите миграции 0023).

### Этап D — API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и первый вертикальный сценарий

1. Реализовать list/create/delete и definitions endpoints.
2. Реализовать `tasks.task_related_to_deal`.
3. Сохранить `Task.deal_id` и `GET /tasks?deal_id=...`.
4. В карточке сделки отобразить:
   - задачи с основной связью-контекстом;
   - дополнительные связанные задачи отдельным блоком, чтобы не смешивать семантику.
5. В карточке задачи показать основную сделку и дополнительные отношения раздельно.
6. Контекстное создание задачи из сделки использует существующий typed FK (Foreign Key — внешний ключ, связывающий записи таблиц), если пользователь выбирает основную сделку; дополнительное отношение создаётся только отдельной командой.
7. После проверки доступа обеспечить переход Deal → Task и Task → Deal.

### Этап E — lifecycle и Outbox

1. Добавить lifecycle hooks для archive/delete endpoints.
2. Добавить snapshot allowlist и RESTRICT/PRESERVE_TOMBSTONE/DETACH.
3. Ввести Outbox/Inbox, worker и идемпотентные consumers.
4. Подключить события `relationship.created`, `relationship.deleted`, `entity.archived`, `entity.deleted`, `product.disabled`, `product.enabled`.
5. Проверить отключение/повторное подключение продукта без потери истории.

### Этап F — проверка расширяемости

Подключить тестовый provider третьего продукта (WMS (Warehouse Management System — система управления складом)/warehouse) и проверить сценарий Deal ↔ Stock Order без импорта внутренних CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks моделей и без изменения таблиц CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks.

## 14. Тестовая матрица

### 14.1 Tenant isolation
- source и target из разных tenant отклоняются;
- tenant из body игнорируется/не принимается;
- запрос только по entity_id невозможен;
- list/get/delete не возвращают отношения другого tenant.

### 14.2 Registry и policy
- неизвестный relation_code;
- неподдерживаемая пара product/type;
- продукт не установлен;
- policy отсутствует (DENY);
- policy выключена;
- definition deprecated или несовместима с версией.

### 14.3 Authorization
- нет relationship.view/manage;
- есть право на Task, нет права на Deal;
- есть право на продукт, нет права на конкретный endpoint;
- запрещённые preview поля не возвращаются;
- route_key не может быть подменён клиентом;
- скрытый endpoint не позволяет определить существование объекта.

### 14.4 Целостность и конкуренция
- дубликат активной пары;
- повторное создание после soft delete;
- symmetric relation A↔B не создаёт две строки;
- self-reference запрещён по умолчанию;
- source_max=1 и target_max=1 соблюдаются при параллельных запросах;
- advisory locks захватываются в стабильном порядке;
- rollback не оставляет частичную связь или audit/outbox запись.

### 14.5 Lifecycle
- archive не удаляет связь;
- RESTRICT блокирует удаление endpoint;
- PRESERVE_TOMBSTONE сохраняет relation и минимальный snapshot;
- DETACH завершает связь без потери истории;
- product disable не удаляет relation;
- product re-enable восстанавливает resolve;
- физический purge не уничтожает данные раньше retention policy.

### 14.6 Интеграция и совместимость
- `Task.deal_id` продолжает работать;
- `GET /tasks?deal_id=...` сохраняет поведение;
- `ContactCompanyLink` не дублируется в generic table;
- typed provider и generic store не создают два экземпляра одной семантической связи;
- карточки Deal и Task показывают связи с корректной обратной подписью;
- Outbox event создаётся атомарно;
- повторная доставка event_id не дублирует обработку;
- существующие тесты tenant isolation и DB (Database — база данных) constraints остаются зелёными.

## 15. Статус реализации на 28.12.2026

Реализован backend-срез универсальных межпродуктовых отношений для текущих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks-связей:
- ORM-модели (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) `ProductRelationship` и `TenantRelationshipPolicy`;
- Alembic migrations `0024_product_relationships`, `0025_typed_relationship_policies`, `0026_relationship_lifecycle` и `0027_entity_archive_restore`;
- trusted definitions для typed relations: `tasks.task_deal_context`, Deal↔Company/Contact/Lead, Task↔Company/Contact/Lead, Company↔Contact через `ContactCompanyLink`, Lead↔Company/Contact;
- generic definition `tasks.task_related_to_deal` для дополнительной связи;
- EntityProvider contracts для Task, Deal, Company, Contact и Lead;
- provider implementations используют публичные query-функции продуктовых сервисов; relationship service не JOIN-ит внутренние таблицы чужих продуктов;
- typed FK (Foreign Key — внешний ключ, связывающий записи таблиц) и `ContactCompanyLink` остаются источниками истины и не дублируются в `product_relationships`;
- единый `GET /relationships`, объединяющий typed и generic отношения с обеих сторон;
- `POST /relationships`, soft-delete `DELETE /relationships/{id}` для generic отношений;
- `GET /relationship-definitions`, `GET /relationship-policies`, `PUT /relationship-policies/{relation_code}`;
- tenant scope, role permissions, provider permission checks, metadata allowlist, защита от конкурентных дублей и транзакционная проверка конечной кратности с advisory locks;
- typed policies включены для существующих организаций миграцией 0025 и для новых организаций при регистрации; generic-связь остаётся выключенной до явного включения;
- Vue `RelationshipPanel` пока подключён к карточкам Deal и Task и обслуживает первый сценарий Task↔Deal.

Реализованы частично:
- lifecycle hooks физического удаления Company, Contact, Lead, Deal и Task;
- политики RESTRICT/PRESERVE_TOMBSTONE/DETACH, минимальные snapshots, tombstone preview для generic relations;
- журнал lifecycle-событий typed/generic отношений и блокировки endpoint при создании generic-связи и удалении объекта.

Реализован Archive/Restore для Company, Contact, Lead, Deal и Task: миграция 0027, идемпотентные API-команды (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), audit events, блокировки endpoints, include_archived, сохранение typed/generic relationships и UI-действия (User Interface — пользовательский интерфейс).

Остаются за пределами завершённого этапа 4:
- отключение/повторное подключение продукта и состояние unavailable;
- Outbox/Inbox worker и периодический запуск retention service;
- Product Registry / Product Availability adapter вместо текущего статического registry providers;
- динамический UI-каталог (User Interface — пользовательский интерфейс) отношений на карточках Company, Contact и Lead и полноценное управление отношениями всех продуктов;
- проверка расширяемости на третьем продукте без импорта его внутренних ORM-моделей (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных).

Этап 4 закрывает lifecycle для текущих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks endpoints. Публичный `GET /relationship-lifecycle-history` обеспечивает tenant-scoped чтение typed/generic истории и tombstones; `POST /relationships/{id}/restore` выполняет безопасное восстановление generic-связи после восстановления endpoint. Bounded retention/purge реализован в `backend/app/modules/relationships/retention.py`, с настройками срока и размера пакета, `SKIP LOCKED` и защитой активных `PRESERVE_TOMBSTONE`.

Проверки этапа 4: полный последовательный backend suite — **131 passed, 1 warning in 170.74s**; отдельный relationship + retention прогон — **24 passed**. Ruff check/format, mypy и frontend type-check/lint прошли. Миграции 0024–0029 применялись только к `crystal_crm_test`; основная `crystal_crm` не изменялась.

## 16. Критерии готовности спецификации

Спецификация 0.3 фиксирует:
- гибридную архитектуру хранения;
- каталог отношений первой очереди;
- семантику основной и дополнительной связи Task↔Deal;
- Entity Reference и Preview;
- контракт definitions/providers;
- DDL (Data Definition Language — язык определения структуры данных) активных generic-отношений, tenant policies и журнала lifecycle-событий;
- правила кратности и конкурентной сериализации;
- tenant policy и многоуровневую авторизацию;
- API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) v1 и коды ошибок;
- lifecycle и удаление;
- Outbox/Inbox;
- транзакционные границы;
- этапы миграций, реализации и тестовую матрицу.

Открытые вопросы, блокирующие проектирование, не оставлены. Консервативные значения по умолчанию:
- межорганизационные отношения запрещены;
- неизвестная policy означает DENY;
- relation definitions публикуются только доверенными продуктами;
- пользовательские relation types в первой версии запрещены;
- soft delete сохраняет историю;
- продукт отключается без удаления отношений;
- typed FK (Foreign Key — внешний ключ, связывающий записи таблиц) остаются источником истины для текущих обязательных/фиксированных связей;
- физическое удаление endpoint подчиняется relation-specific lifecycle policy.

**Следующие этапы реализации:** этапы 4–5 закрыты для текущих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks endpoints. Transactional Outbox/Inbox и worker реализованы, периодический retention service подключён к worker. Далее — Product Registry adapter, динамический UI-каталог (User Interface — пользовательский интерфейс) и проверка расширяемости на третьем продукте; production consumers подключаются вместе с реальными продуктовыми сценариями. Актуальный порядок и критерии находятся в `№ 01 — План работ Crystal Platform — 2026-12-28.md`. Миграции и операции над постоянными БД отдельно проверять и выполнять только с разрешения.


## 17. Проверка фактической реализации и продолжение работ (27.12.2026)

Проверен локальный backend и расширен typed-provider слой. Текущий набор providers покрывает существующие typed-связи CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) и Tasks; универсальный сервис не читает внутренние таблицы продуктов напрямую.

### 17.1 Проверено непосредственно в локальном проекте

- `ProductRelationship` и `TenantRelationshipPolicy` соответствуют миграциям 0024/0025.
- Существующие связи `Task.deal_id`, FK (Foreign Key — внешний ключ, связывающий записи таблиц) в Deal/Task/Lead и `ContactCompanyLink` остаются источниками истины.
- Typed definitions/provider contracts зарегистрированы для Task, Deal, Company, Contact и Lead.
- Product providers используют публичные query-функции собственных доменных сервисов. Relationship service получает типизированные записи через контракт провайдера и не выполняет JOIN чужих продуктовых таблиц.
- Typed-представления включают обе стороны: Deal↔Company/Contact/Lead, Task↔Company/Contact/Lead, Company↔Contact, Lead↔Company/Contact и Task↔Deal.
- Generic-связь `tasks.task_related_to_deal` хранится отдельно, имеет tenant scope, soft delete, проверку прав обоих endpoints и tenant policy.
- Миграция 0025 добавляет typed policies существующим организациям, не перезаписывая уже настроенные значения. Регистрация новых организаций создаёт полный набор typed policies в той же транзакции.
- API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) подключён в общий v1 router. Vue RelationshipPanel остаётся подключённым к карточкам Deal и Task.

### 17.2 Реализация typed providers

- В `providers.py` добавлены EntityProvider для Company, Contact и Lead; расширены Task и Deal providers.
- В `deals/service.py`, `tasks/service.py`, `leads/service.py` добавлены tenant-scoped публичные query-функции для выборки собственных доменных связей.
- В `contacts/service.py` добавлены публичные выборки `ContactCompanyLink` для обеих сторон отношения.
- В `definitions.py` добавлены trusted typed definitions; существующее generic definition `tasks.task_related_to_deal` сохранено.
- В `register_organization.py` централизовано создание typed policies для всех typed definitions.
- Добавлена миграция `0025_typed_relationship_policies`; её downgrade защищён от удаления настроенных организацией typed policies.
- Интеграционный тест подтверждает двустороннее чтение связей и отсутствие записей этих typed-связей в `product_relationships`.

### 17.3 Проверки

- Ruff check/format для всех изменённых backend-модулей и тестов: успешно.
- compileall для relationships, продуктовых query-сервисов, регистрации организации, миграции и тестов: успешно.
- mypy: успешно, 11 source files.
- Изолированный `tests/test_relationships.py`: **13 passed in 16.30s**.
- Изолированный `tests/test_migrations.py`: **3 passed in 32.85s**.
- Полный последовательный backend Pytest: **112 passed, 1 warning in 118.69s**.
- Проверены typed и generic storage, направление и обратное чтение, tenant scope, policy, permissions, кратность, конкуренция, rollback и миграционный downgrade guard.
- Миграции и автоматическая очистка выполнялись только в `crystal_crm_test` по разрешению пользователя. Основная `crystal_crm` не изменялась.
- Единственное предупреждение: StarletteDeprecationWarning о совместном использовании `httpx` и `starlette.testclient`; на результат не повлияло.
- Graphify snapshot не включает новые файлы рабочего дерева. Архитектурные связи индексированной части проверялись Graphify; новые и изменённые реализации — прямым чтением исходников и тестами.
- `git diff --check`: успешно.

> Раздел 17 фиксирует историческое состояние после этапа typed providers. Его список незавершённых задач относится к тому моменту; последующие реализации описаны в разделах 18–21, а текущие статусы и оставшиеся работы — в едином плане Crystal Platform.

### 17.4 Оставшиеся обязательные задачи

1. Добавить публичное чтение typed lifecycle history и отображение tombstones в API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/UI (User Interface — пользовательский интерфейс).
2. Определить retention/purge и безопасное восстановление endpoint.
3. Спроектировать и внедрить Transactional Outbox/Inbox отдельно от синхронного CRUD (Create, Read, Update, Delete — операции создания, чтения, изменения и удаления данных) отношений.
4. Заменить ограниченный статический registry регистрацией доверенных продуктовых контрактов после появления Product Registry.
5. Расширить UI (User Interface — пользовательский интерфейс) от фиксированной пары Task↔Deal к динамическому каталогу отношений на карточках Company, Contact и Lead.
6. Проверить расширяемость на третьем продукте без импорта его внутренних ORM-моделей (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) в чужие модули.

Текущий этап typed providers завершён для существующих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks-связей. Подсистема отношений ещё не является полностью завершённой платформенной подсистемой: typed lifecycle history API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), retention/purge, Outbox/Inbox, Product Registry и динамический UI (User Interface — пользовательский интерфейс) остаются следующими этапами.

## 18. Реализация Lifecycle — 28.12.2026

### 18.1 Контракт и модель данных

- `RelationshipDefinition` задаёт отдельные `source_delete_policy` и `target_delete_policy`.
- Все текущие typed definitions используют `DETACH`: действующая FK (Foreign Key — внешний ключ, связывающий записи таблиц)/link-связь завершается правилами владельца продукта, но её lifecycle-событие сохраняется.
- Generic definition `tasks.task_related_to_deal` использует `PRESERVE_TOMBSTONE` с обеих сторон.
- Для typed и generic отношений создана таблица `relationship_lifecycle_events` (миграция `0026_relationship_lifecycle`). Она хранит идентичность обеих сторон, relation code/version, сторону удаления, политику, версию snapshot, allowlisted snapshot, metadata, причину, автора, время и operation ID (Identifier — идентификатор объекта или записи).
- Snapshot версии 1 содержит только `product_code`, `entity_type`, `entity_id` и `display_name`. Телефон, email, комментарии и другие персональные/чувствительные поля не копируются.
- Для generic `PRESERVE_TOMBSTONE` сохраняет строку активной и записывает `source_deleted_at/target_deleted_at` плюс snapshot. API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) возвращает tombstone preview со статусом `deleted` и без route key.
- Для generic `DETACH` выставляется `deleted_at`; исходная строка и lifecycle event сохраняют историю. `RESTRICT` возвращает 409 до каких-либо изменений.
- Удаление Company, Contact, Lead, Deal и Task вызывает lifecycle service до физического удаления. Typed FK (Foreign Key — внешний ключ, связывающий записи таблиц) и `ContactCompanyLink` остаются источниками истины; lifecycle service не переносит их в generic storage.
- Providers блокируют endpoint через публичные функции продуктовых сервисов. Создание generic relation блокирует оба endpoint в стабильном порядке; удаление блокирует удаляемый endpoint. Это сериализует создание generic-связи с удалением объекта.

### 18.2 Проверки и фактический статус

- `tests/test_relationships.py`: **18 passed**.
- `tests/test_migrations.py`: **4 passed**.
- Ruff check: успешно; Ruff format: успешно.
- mypy: успешно, 12 source files.
- Alembic head: `0026_relationship_lifecycle`.
- Тесты проверяют generic tombstone, allowlist snapshot, RESTRICT без частичных изменений, DETACH с сохранением истории, typed history для Company↔Deal/Task/Lead/Contact, сериализацию конкурентного создания связи и удаления endpoint.
- Миграция 0026 применялась тестовой инфраструктурой только к `crystal_crm_test`. Основная `crystal_crm` не изменялась.

### 18.3 Ограничения, которые остаются

- Archive/Restore реализован отдельно от физического удаления. Миграция 0027 добавляет `archived_at` и `archived_by` для Company, Contact, Lead, Deal и Task.
- Архивирование идемпотентно, выполняется под row lock и записывает audit event в той же транзакции. Повторный archive/restore не создаёт повторный audit event.
- Архивирование не применяет delete policies: typed FK (Foreign Key — внешний ключ, связывающий записи таблиц), `ContactCompanyLink` и generic relationships сохраняются без изменений; previews показывают `lifecycle_state=archived`.
- Обычные списки исключают архивные записи; `include_archived=true` включает их. Изменение основных полей и создание новых typed/generic relationships с архивными endpoints блокируется.
- UI (User Interface — пользовательский интерфейс) предоставляет Archive/Restore на карточках всех пяти сущностей, переключатель включения архивных объектов в списках и archived badge в RelationshipPanel.
- Typed tombstones записываются в `relationship_lifecycle_events` и доступны через `GET /relationship-lifecycle-history`; обычный `GET /relationships` продолжает показывать только текущие typed FK (Foreign Key — внешний ключ, связывающий записи таблиц)/link relations.
- Отключение продукта и состояние `unavailable` не реализованы; это не должно подменяться физическим удалением.
- Bounded retention/purge lifecycle events и soft-deleted generic rows реализован; восстановление физически удалённого endpoint выполняется только продуктом-владельцем, после чего Relationship Service может восстановить generic relationship при выполнении всех проверок.
- `RESTRICT` и `DETACH` реализованы в общем обработчике и покрыты тестами через локальные варианты definition; в текущем production registry ни одна существующая связь не настроена на RESTRICT или generic DETACH.

**Исторический вывод раздела 18 (до завершения подэтапов):** на момент фиксации этого раздела публичный typed lifecycle history API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и retention/purge ещё отсутствовали. Они реализованы в последующем завершении этапа 4; актуальный статус приведён в разделе 15 и актуальном плане работ.

## 19. Реализация Archive/Restore — 28.12.2026

### 19.1 Семантика

Archive/Restore — отдельное состояние бизнес-объекта, не разновидность физического удаления и не lifecycle policy отношения.

- Поддерживаемые сущности: Company, Contact, Lead, Deal и Task.
- Архивирование не вызывает RESTRICT, PRESERVE_TOMBSTONE или DETACH.
- Typed FK (Foreign Key — внешний ключ, связывающий записи таблиц), ContactCompanyLink и generic relationships остаются неизменными и продолжают разрешаться.
- Provider preview возвращает lifecycle_state=archived для архивной стороны; после восстановления возвращается active.
- Архивный объект не включается в обычные списки. Параметр include_archived=true включает архивные записи в список вместе с активными.
- Изменение основных полей архивного объекта и создание новых typed/generic relationships с ним запрещены с HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) 409.
- Восстановление снимает архивные отметки и не создаёт связи заново: исходные отношения становятся активными автоматически.
- Архивирование и восстановление идемпотентны; повторный вызов не создаёт повторную audit-запись.

### 19.2 Хранение и транзакции

- Миграция 0027_entity_archive_restore добавляет archived_at и archived_by в таблицы companies, contacts, leads, deals, tasks.
- Для archived_by используется FK (Foreign Key — внешний ключ, связывающий записи таблиц) на users.id (Identifier — идентификатор объекта или записи) с ON DELETE SET NULL; добавлены tenant-aware индексы по tenant_id, archived_at.
- ArchivableMixin применяется только к указанным пяти моделям, не распространяя архивный lifecycle на все tenant-сущности.
- Доменные archive/restore операции сначала блокируют endpoint через SELECT FOR UPDATE, затем обновляют состояние и записывают audit event в той же транзакции.
- Commit выполняет доменный сервис. При ошибке транзакция не должна оставлять частично обновлённый archive state.
- Downgrade миграции 0027 запрещён, если хотя бы в одной из пяти таблиц остаются архивные объекты.

### 19.3 API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и интерфейс

Для каждого из пяти продуктов добавлены:
- POST /{entity_id}/archive;
- POST /{entity_id}/restore;
- include_archived в list endpoint.

Операции требуют соответствующего product manage permission и tenant context.

Frontend:
- общий компонент ArchiveRestoreAction на формах Company, Contact, Lead, Deal и Task;
- переключатель «Показать архивные» на списках всех пяти сущностей;
- отметка «В архиве» в строках списка;
- RelationshipPanel показывает состояние архивного endpoint и скрывает создание/удаление связей со стороны архивной карточки.

### 19.4 Проверки

- tests/test_entity_archive.py: **6 passed** — все пять типов сущностей, идемпотентность, фильтрация списков, запрет изменения, typed/generic relationship preservation, запрет новых связей и восстановление.
- tests/test_migrations.py: **5 passed** — upgrade/downgrade и защита миграции 0027 от потери архивных данных.
- Полный последовательный backend Pytest: **125 passed, 1 warning in 160.54s**.
- Ruff check/format: успешно.
- compileall: успешно.
- mypy: успешно, 89 source files.
- Frontend npm (Node Package Manager — менеджер пакетов Node.js) run type-check: успешно.
- Frontend npm (Node Package Manager — менеджер пакетов Node.js) run lint: 0 warnings, 0 errors.
- Alembic head: 0027_entity_archive_restore.
- git diff --check: успешно.
- Миграции и очистка применялись только к crystal_crm_test. Основная crystal_crm не изменялась.

Единственное предупреждение полного Pytest — StarletteDeprecationWarning об использовании httpx с starlette.testclient; оно не повлияло на результат.

### 19.5 Что остаётся в этапе 4

1. Публичный API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) чтения typed lifecycle history и отображение tombstones.
2. Retention/purge lifecycle events и relationship tombstones.
3. Правила безопасного восстановления физически удалённого endpoint и retention сроков.
4. Дополнительные тесты tenant isolation, rollback и конкурентных archive/restore операций.

Archive/Restore завершён в рамках текущего набора CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks-сущностей. Этап 4 остаётся открытым до завершения typed lifecycle history API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и retention/purge.


## 20. Retention и безопасная очистка lifecycle history — 28.12.2026

### 20.1 Политика хранения

- Срок хранения lifecycle history по умолчанию — 2555 дней (7 лет).
- Настройка срока: `CRYSTAL_RELATIONSHIP_HISTORY_RETENTION_DAYS`, допустимый диапазон 1–36500 дней.
- Размер одной порции очистки по умолчанию — 500 строк.
- Настройка пакета: `CRYSTAL_RELATIONSHIP_RETENTION_BATCH_SIZE`, допустимый диапазон 1–5000.
- Retention распространяется на `relationship_lifecycle_events` и soft-deleted записи `product_relationships`.
- Retention не удаляет доменные Company, Contact, Lead, Deal или Task и не запускает физическое удаление endpoint.

### 20.2 Алгоритм purge

- `purge_configured_relationship_data(session)` выполняет одну ограниченную порцию очистки с параметрами из Settings.
- Сервис не выполняет commit: транзакцией владеет вызывающий worker/maintenance процесс.
- Кандидаты выбираются в порядке возраста и блокируются через `FOR UPDATE SKIP LOCKED`; несколько worker-процессов могут безопасно обрабатывать разные порции.
- Lifecycle event удаляется только после retention cutoff и только если он не нужен активной generic relationship с незавершённым tombstone.
- Generic relationship удаляется физически только если она уже soft-deleted, срок её удаления истёк и у неё нет более свежей lifecycle history.
- Активные `PRESERVE_TOMBSTONE` relationships (строка не soft-deleted, но одна из сторон помечена deleted) и соответствующие события не очищаются, пока связь сохраняет tombstone.
- Истёкшие DETACH/soft-deleted generic rows и их устаревшие lifecycle events могут быть очищены одной или несколькими пакетными операциями.

### 20.3 Восстановление и границы

- Физически удалённый endpoint восстанавливается исключительно продуктом-владельцем; retention service не воссоздаёт доменные сущности.
- После восстановления endpoint Relationship Service может восстановить generic relationship, пока исходная запись и lifecycle event доступны и все проверки policy, definition version, прав, duplicate и cardinality проходят.
- После истечения retention и удаления необходимой lifecycle history автоматическое восстановление связи не обещается; клиент получает отказ, а не реконструкцию по неполному snapshot.
- Периодический запуск purge подключён к платформенному worker этапа 5 Outbox/Inbox. Отдельный scheduler не создавался.

### 20.4 Миграция и проверки

- Migration `0029_relationship_retention` добавляет индекс по `relationship_lifecycle_events.occurred_at` и частичный индекс по `product_relationships.deleted_at`.
- Проверены retention cutoff, защита активного tombstone, purge DETACH-записи, пакетные ограничения и tenant-scoped чтение истории.
- Полный последовательный backend suite: **131 passed, 1 warning in 170.74s**.
- Отдельный relationship + retention прогон: **24 passed**.
- Миграции и тестовая очистка выполнялись только в `crystal_crm_test`; основная `crystal_crm` не изменялась.


## 21. Transactional Outbox/Inbox и worker — 28.12.2026

### 21.1 Архитектурное решение

- Outbox/Inbox — отдельная инфраструктура Platform Core. Это не AuditLog и не прямой вызов обработчика из доменного сервиса.
- Текущий транспорт — PostgreSQL-backed durable queue внутри модульного монолита. Redis/Celery и отдельный брокер не вводились: для текущей топологии они не требуются.
- Domain service создаёт Outbox event в своей текущей AsyncSession до commit. Helper `publish_event()` никогда не фиксирует транзакцию самостоятельно.
- После commit worker видит событие и распределяет его зарегистрированным trusted consumers.
- Consumer handler получает ту же AsyncSession и не должен выполнять самостоятельный commit. Его изменения, Inbox marker и delivery ACK фиксируются одной транзакцией.
- Гарантия доставки — at-least-once. Exactly-once side effects достигаются в пределах одной БД за счёт атомарного Inbox + handler transaction и уникального ключа consumer/event.

### 21.2 Event envelope

`EventEnvelope` (schema version 1) содержит:
- `event_id` — UUID (Universally Unique Identifier — универсальный уникальный идентификатор) события;
- `tenant_id` — обязательный tenant scope;
- `event_type` — доменный код события;
- `schema_version` — версия payload;
- `occurred_at` — время доменного факта;
- `producer` — доверенный код продукта/платформенного модуля;
- `correlation_id` и `causation_id` — опциональная трассировка процесса;
- `payload` — JSON (JavaScript Object Notation — формат обмена структурированными данными) object; массивы и скалярные payload запрещены.

### 21.3 Таблицы

- `outbox_events`: неизменяемый event envelope, время создания и `dispatched_at`. Частичный индекс выбирает ещё не распределённые события.
- `event_deliveries`: отдельное состояние доставки каждому consumer — pending, processing, delivered или dead; счётчик попыток, replay cycle, lease, доступность следующей попытки и last error type.
- `event_delivery_attempts`: append-only журнал исходов delivered, duplicate, retry, dead и lease_expired с временем начала/завершения и номером попытки/replay cycle.
- `inbox_messages`: маркер успешно обработанного события с UNIQUE `(consumer_code, event_id)`.
- Миграция `0030_transactional_outbox_inbox` создаёт все четыре таблицы и индексы. Downgrade запрещён, если в таблицах остаются события, доставки, попытки или Inbox.

### 21.4 Публикация и распределение

- `publish_event(session, ...)` проверяет event type, producer, schema version и JSON (JavaScript Object Notation — формат обмена структурированными данными)-совместимость payload, затем добавляет OutboxEvent в текущую транзакцию.
- Событие не может попасть в worker, пока не зафиксирована бизнес-транзакция.
- Worker выбирает пакет нераспределённых событий с `FOR UPDATE SKIP LOCKED`, создаёт EventDelivery для каждого consumer, подписанного на event type, и отмечает событие распределённым.
- Если подписчика ещё нет, Outbox event сохраняется без delivery. Позже зарегистрированный consumer может получить его через контролируемый replay.
- Consumer registry содержит только доверенные обработчики, зарегистрированные кодом приложения. Произвольный код из БД или пользовательский plugin не исполняется.

### 21.5 Claim, retry, Inbox и replay

- Claim выбирает pending due deliveries и processing deliveries с истёкшим lease; используется `FOR UPDATE SKIP LOCKED`.
- При claim фиксируются worker ID (Identifier — идентификатор объекта или записи), locked_at и номер попытки. Lease позволяет восстановить доставку после аварийного завершения worker.
- Временная ошибка приводит к retry с экспоненциальным backoff; после max attempts delivery получает статус dead.
- При истечении lease без завершённого handler в журнал записывается lease_expired. Превышение лимита попыток переводит зависшую delivery в dead.
- Перед handler worker вставляет Inbox marker через PostgreSQL `ON CONFLICT DO NOTHING`. При уже существующем Inbox handler пропускается, а delivery подтверждается как duplicate.
- Inbox insert, handler side effects, запись EventDeliveryAttempt и ACK выполняются в одной транзакции. При исключении транзакция целиком откатывается, после чего отдельная транзакция фиксирует retry/dead.
- `replay_dead_delivery()` возвращает dead delivery в очередь с новым replay cycle. Успешный Inbox не удаляется и не сбрасывается: повторно исполнить уже подтверждённый side effect нельзя.

### 21.6 Worker lifecycle и эксплуатация

- Worker реализован в `backend/app/modules/events/worker.py` и запускается из FastAPI lifespan.
- При shutdown приложение выставляет stop event и ждёт завершения цикла до `CRYSTAL_EVENT_WORKER_SHUTDOWN_TIMEOUT_SECONDS`; после тайм-аута задача отменяется, незавершённая транзакция откатывается, а lease позволит другому процессу повторить delivery.
- Несколько API-процессов (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) могут запускать worker одновременно: конкурентное распределение обеспечивается PostgreSQL row locks и SKIP LOCKED.
- Worker периодически вызывает `purge_configured_relationship_data()` из этапа 4.
- Настройки: `CRYSTAL_EVENT_WORKER_ENABLED`, `CRYSTAL_EVENT_WORKER_POLL_INTERVAL_SECONDS`, `CRYSTAL_EVENT_WORKER_BATCH_SIZE`, `CRYSTAL_EVENT_WORKER_MAX_ATTEMPTS`, `CRYSTAL_EVENT_WORKER_LEASE_SECONDS`, `CRYSTAL_EVENT_WORKER_RETRY_BASE_SECONDS`, `CRYSTAL_EVENT_WORKER_RETRY_MAX_SECONDS`, `CRYSTAL_EVENT_WORKER_SHUTDOWN_TIMEOUT_SECONDS`, `CRYSTAL_RELATIONSHIP_RETENTION_INTERVAL_SECONDS`.
- Structured logs фиксируют dispatch/cycle, delivered/retry/dead и retention counters; `delivery_counts()` агрегирует состояние очереди, а `event_delivery_attempts` сохраняет диагностику каждой попытки.

### 21.7 Подключённые доменные события

События создаются до commit соответствующего изменения:
- `crm.deal.won` — сделка впервые переходит в won (включая создание на won stage);
- `tasks.task.completed` — задача создаётся или переводится в done;
- `entity.archived` и `entity.restored` — Archive/Restore Company, Contact, Lead, Deal, Task;
- `entity.deleted` — lifecycle hook физического удаления endpoint;
- `relationship.created` и `relationship.deleted` — generic relationships.

Payload содержит идентификаторы и минимальный контекст, не копирует полные доменные записи и персональные поля.

### 21.8 Проверки и границы

- Проверены rollback Outbox вместе с бизнес-транзакцией, fanout по подпискам, идемпотентный Inbox, retry/dead-letter, replay с новым cycle, восстановление после истёкшего lease и graceful worker shutdown.
- Проверена атомарность side effects: handler добавляет запись и затем выбрасывает исключение; запись и Inbox откатываются вместе, после replay успешный side effect фиксируется ровно один раз.
- Проверен доменный сценарий перехода сделки в won: событие записано в Outbox в транзакции update.
- Полный последовательный backend suite: **138 passed, 1 warning in 238.76s**; отдельный events + migrations прогон — **12 passed**; event suite после усиления rollback/replay assertions — **6 passed**.
- Ruff check/format, compileall и mypy (97 source files) прошли.
- Production consumers пока не подключены; их регистрация появится вместе с реальными контрактами Product Registry и сценариями следующих продуктов.
- Миграции и тестовая очистка выполнялись только в `crystal_crm_test`; основная `crystal_crm` не изменялась.
