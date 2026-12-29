# Этап 0 — аудит фундамента Crystal Platform

**Дата:** 29.12.2026  
**Статус:** структурный аудит завершён; сверка точного локального Git HEAD с Graphify snapshot не подтверждена.  
**Репозиторий Graphify:** Dennchik/CRM  
**Индекс:** commit `08ef8ac3cd03beed9677f190f504fec62dea64ae`, 5 001 узел, 15 139 связей; на момент проверки возраст индекса около часа.

## 1. Область и метод

Graphify использован как основной источник карты символов, импортов, вызовов и связанных тестов. Затем выборочно прочитаны локальные исходники и тесты. Проверялись Platform Core Identity, Membership, tenant context, TDM, Product Registry, события, продуктовые зависимости и сценарии удаления/деактивации.

`node_modules` и папка Vite не анализировались. Исходный код, миграции и базы данных не изменялись. Runtime-тесты в рамках этого этапа не запускались.

Ограничение проверки: Git CLI отсутствует в PATH удалённого окружения, поэтому точный локальный HEAD и `git status` сравнить с Graphify snapshot не удалось. Выборочно прочитанные локальные файлы подтверждают основные найденные Graphify структуры, но это не заменяет полную сверку commit SHA.

## 2. Карта фактических зависимостей

```text
Platform Core DB
  User ───── AuthSession
   │
   └──── Membership ───── Organization
                             │
                             └──── TenantDatabasePlacement ─── DatabaseCluster
                                         │
                                         └──── TenantDatabaseOperation
                                                    │
Core Outbox ── Core handlers ── TDM Worker ── Lifecycle ── Tenant DB

Tenant DB
  ├── Product Entitlements / Installations / Configuration
  ├── CRM business modules
  ├── Tasks
  ├── Warehouse
  ├── Relationships / in-process providers
  └── Tenant Outbox ── EventDelivery / Inbox ── registered consumers
```

Organization Group и Branch/Division в текущем индексе как предметные модели не обнаружены.

## 3. Подтверждённые инварианты

### 3.1. Глобальный пользователь и членство

- `User`, `Organization`, `AuthSession` и `Membership` существуют в `backend/app/platform_core/identity/models.py`.
- `Membership` содержит `tenant_id` и `user_id`; уникальность установлена на паре `(tenant_id, user_id)`. Модель допускает одного пользователя в нескольких организациях.
- `list_memberships()` возвращает членства пользователя; `get_active_membership()` проверяет активность членства и организации.
- Frontend хранит выбранный `tenantId`, отображает список членств и позволяет выбрать рабочую организацию.
- Tenant context проверяется по `X-Tenant-ID` через Core DB до открытия отдельной Tenant DB.

**Пробел:** производственный сценарий добавления уже существующего глобального User в другую Organization не найден. Graphify нашёл создание Membership только в двух ветках регистрации организации. Регистрация проверяет глобальную уникальность email и создаёт нового User. Найденный тестовый helper добавляет пользователя напрямую в тесте, но это не production API. Текущие тесты изоляции в основном используют разные User для разных организаций; сценарий «один User — две независимые Organization» end-to-end не подтверждён.

### 3.2. Владелец организации

- Владелец представлен ролью `owner` в Membership; отдельного `owner_user_id` в модели Organization нет.
- `deactivate_core_member()` запрещает деактивацию Membership с ролью owner.
- Поиск не обнаружил production-сценария передачи владения или смены владельца.

**Пробел:** независимость жизненного цикла Organization от первоначального владельца на уровне полного пользовательского процесса не доказана. Нужен отдельный сценарий передачи владения до того, как можно будет безопасно разрешить уход/деактивацию владельца.

### 3.3. Физическое удаление Membership и исторические назначения

- Деактивация Membership сохраняет прежние назначения сделок и задач; Core публикует событие, TDM создаёт tenant-side уведомление и список назначений.
- Переназначение выполняется вручную. Тесты проверяют сохранение назначений и запрет новых назначений неактивному участнику.
- В legacy-миграции `backend/migrations/versions/0020_membership_assignment_foreign_keys.py` существуют FK с `ON DELETE RESTRICT` от назначений сделок/задач к Membership.
- В новой схеме `migrations_core` Membership находится в Core DB, а `migrations_tenant` создаёт tenant-side уведомления и назначения без FK на Core Membership. Между разными PostgreSQL базами такой обычный FK невозможен.
- Тест `test_inactive_membership_keeps_assignments_and_blocks_delete` использует общую legacy-сессию и доказывает ограничение старой топологии, но не доказывает защиту физического удаления в раздельной Core DB + Tenant DB.

**Риск:** при переходе на физически раздельные базы legacy FK больше не может быть единственным механизмом запрета удаления Membership. В Core-модели FK Membership к User и Organization настроены с `ON DELETE CASCADE`. В текущем коде отдельный production hard-delete endpoint/service Membership не найден, но явный межбазовый guard для будущего удаления также не подтверждён. Это необходимо закрыть до появления любого физического удаления User/Organization/Membership.

### 3.4. TDM и независимость Tenant DB

Подтверждены:
- `TenantDatabasePlacement` с уникальным размещением на `tenant_id`;
- `TenantDatabaseOperation` с tenant/placement scope, idempotency key, lease, retry и статусами;
- production-обработчики `validate`, `backup`, `restore`, `move`, `decommission`;
- отдельный TDM Worker и `TenantDatabaseLifecycleService`;
- проверка физической identity базы, раздельные runtime/migration/provisioning роли, ссылки на секреты вместо хранения паролей;
- backup artifacts, проверка backup перед restore/decommission, отдельная целевая база при restore;
- TDM endpoints ограничены platform operator и используют idempotency keys.

Есть unit- и integration-тесты в `backend/tests/test_database_registry.py`, `backend/tests/test_deletion_governance.py`, `backend/tests_unit/test_tdm_preflight.py`, `test_tdm_registration.py` и связанных файлах. Graphify связывает не все runtime/worker пути с тестами; его coverage для тестовых связей частичный. Фактический прогон тестов в этом этапе не выполнялся.

### 3.5. Фактическое подключение бизнес-API к Tenant DB

**Критический архитектурный пробел.**

- `get_db_session()` в `backend/app/core/database.py` прямо описан как legacy shared-database dependency.
- Graphify нашёл 111 использований `Depends(get_db_session)` в API слоях.
- Новый `get_tenant_db_session()` открывает физическую Tenant DB через resolver после проверки Core Membership.
- По индексу `require_core_product()`, использующий `get_tenant_db_session()`, вызывается только из `backend/app/api/v1/endpoints/warehouse_stock.py`.
- Большинство endpoints CRM, Tasks, Warehouse, Deals, Contacts, Leads, Relationships, Product Registry и других областей по-прежнему используют legacy `get_db_session()`.

**Вывод:** инфраструктура Core DB + Tenant DB и TDM реализована, но миграция бизнес-API на реальную маршрутизацию в отдельные Tenant DB не завершена. Нельзя считать изоляцию физически завершённой только по наличию Registry и TDM. Этот пробел должен стать одним из главных приоритетов следующих этапов.

### 3.6. Подписки и права на продукты

- Модель `TenantProductEntitlement` находится в Tenant DB и задаёт право конкретной организации на конкретный продукт, источник, статус и период действия.
- Есть `TenantProductInstallation` и `TenantProductConfiguration`.
- Поиск не обнаружил модели `Subscription`, биллинга, тарифных планов, счетов или квот. Найденный `CoreSubscription` относится к регистрации обработчиков событий, а не к коммерческой подписке.

**Пробел:** entitlement нельзя считать подпиской. Владелец будущей Subscription должен быть Organization; коммерческая модель пока не подтверждена кодом.

### 3.7. Межмодульные контракты и события

Подтверждены:
- Product Manifest с зависимостями, permissions, capabilities, data ownership, событиями и relationship definitions;
- реестр продуктов и provider registry;
- tenant-side Outbox/Inbox, EventEnvelope с `tenant_id` и `schema_version`, доставка, retry, dead-letter и replay;
- отдельный Core Outbox для системных событий регистрации и деактивации Membership.

Ограничения:
- Tenant Outbox/Inbox и EventDelivery принадлежат конкретной Tenant DB; это не подтверждает наличие единого platform-wide event stream для межорганизационной агрегации.
- Механизм проверки активного Membership привязан к конкретной Organization. Групповая делегация доступа и cross-organization authorization contract не найдены.
- `tasks/service.py` напрямую импортирует модели и сервисы CRM (Company, Contact, Deal, Lead); `deals/service.py` также импортирует CRM-модели/сервисы соседних модулей. Это усиливает внутреннюю связанность модульного монолита.
- `relationships/providers.py` служит внутрипроцессным адаптером и вызывает сервисы CRM/Tasks. Это полезная точка интеграции, но не эквивалент публичного межпродуктового API для отдельного внешнего модуля.

**Пробел:** для будущего Organization Group понадобится отдельный контракт публикации разрешённых межорганизационных данных, аудит делегирования и отзыв полномочий. Нельзя просто подключить группу к текущему tenant-local event worker или внутренним ORM-моделям.

### 3.8. Organization Group и Branch/Division

- Поиск Graphify не обнаружил `OrganizationGroup`, `OrganizationGroupMembership`, `OrganizationGroupUser`.
- Модели Branch/Division как дочерних подразделений Organization не обнаружены.
- Это соответствует текущей границе объёма: будущий модуль группы компаний пока не реализуется.

## 4. Приоритетный список пробелов

| Приоритет | Пробел | Что потребуется проверить/закрыть |
| --- | --- | --- |
| Критический | 111 legacy API-сессий вместо реальной Tenant DB маршрутизации | Инвентаризировать endpoints и перевести бизнес-сессии на Core-verified tenant resolver |
| Высокий | Нет production-процесса добавления существующего User в другую Organization | Приглашение/присоединение, повторное использование глобального User, отдельное Membership |
| Высокий | Legacy FK RESTRICT не переносится через границу Core DB / Tenant DB | Межбазовый запрет физического удаления и безопасный lifecycle User/Organization/Membership |
| Высокий | Нет подтверждённого cross-organization API/event contract | Публичные версии контрактов, scopes, делегирование, аудит и отзыв доступа |
| Высокий | Внутренние прямые зависимости между продуктами | Отделить продуктовые контракты от прямых ORM/service imports там, где это пересекает продуктовые границы |
| Средний | Нет Subscription/billing модели | Спроектировать Subscription на Organization, отдельно от entitlement |
| Средний | Нет передачи владения Organization | Определить owner transfer и гарантии непрерывности управления |
| Плановый | Нет Organization Group и Branch/Division | Не реализовывать в этом треке; сохранить архитектурные точки расширения |

## 5. Проверенные тестовые сценарии и ограничения покрытия

- RBAC и tenant isolation проверяют запрет доступа к чужому tenant и неактивному Membership.
- Эти тесты не подтверждают сценарий одного User в двух Organization.
- Membership lifecycle tests подтверждают сохранение назначений, уведомления и ручное переназначение.
- Legacy hard-delete test не подтверждает тот же инвариант при раздельных Core/Tenant DB.
- Product Registry tests подтверждают выдачу/отзыв entitlement и состояния установки, но не коммерческую подписку.
- TDM имеет unit/integration тесты; Graphify test links неполны и не заменяют фактический запуск.
- Runtime-тесты не запускались в рамках этапа 0.

## 6. Решение по этапу 0

**Структурный аудит и карта зависимостей выполнены.** Подтверждённые инварианты и пробелы перечислены выше. Этап 1 не начинался.

Перед закрытием baseline необходимо получить точное подтверждение, что Graphify snapshot соответствует текущему локальному HEAD. На удалённом устройстве команда Git не найдена в PATH; локальные файлы сверены выборочно. До этой сверки результаты следует считать аудитом Graphify snapshot `08ef8ac3` с локальной выборочной верификацией, а не утверждением о полном совпадении всех файлов рабочего дерева.
