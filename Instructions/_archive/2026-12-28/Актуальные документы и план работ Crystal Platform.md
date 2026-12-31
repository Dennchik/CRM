# Актуальные документы и план работ Crystal Platform

**Дата актуализации:** 28.12.2026
**Назначение:** единая точка входа в утверждённую архитектуру, фактическое состояние проекта и актуальную последовательность инженерных работ.

## 1. Как пользоваться документами

Документы имеют разные назначения. Не следует трактовать каждый из них как независимый источник правил.

### Обязательные правила и процесс работы

1. Корневой `AGENTS.md` — обязательные правила для агента: ограничения анализа и изменений, архитектурные требования, документация, проверки, отчёт и интерактивный вопрос после задачи.
2. `Work-Order.md` — последовательность выполнения инженерной задачи. Применяется совместно с `AGENTS.md` и не может отменять его требования.

### Архитектура и технические решения

3. `Архитектура ядра Crystal Platform.md` — утверждённая целевая архитектура платформы, Platform Core, продуктовых границ, безопасности и взаимодействий.
4. `Спецификация универсальных межпродуктовых связей Crystal Platform.md` — техническая модель отношений, Entity Reference, definitions/providers, гибридного хранения, API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), авторизации, lifecycle, Outbox/Inbox и тестов.
5. [Проект Tenant Database Manager Crystal Platform.md](../../Проект%20Tenant%20Database%20Manager%20Crystal%20Platform.md) — проектируемая техническая спецификация целевой модели Platform Core DB (Database — база данных) + Tenant DB (Database — база данных), registry, routing, pools, provisioning, migrations, backup/restore и tenant move. Статус документа — черновик v0.1, не утверждённая реализация.
6. Специализированные технические спецификации — решения в пределах конкретных подсистем. Они не могут противоречить утверждённой архитектуре платформы.

### Фактическое состояние и планирование

6. Настоящий документ — актуальный реестр статусов и ближайших работ: раздел 3 фиксирует подтверждённое состояние, а раздел 4 — единственную актуальную последовательность следующих этапов.
7. `Аудит текущей архитектуры Crystal Platform.md` — исследовательский baseline на указанных в нём Graphify snapshot и локальных файлах. Позднейшая актуализация в конце документа уточняет первоначальные выводы; при расхождении используй более свежий локальный факт и настоящий реестр.
8. `Отчёт реализации межпродуктовых связей — 2026-12-27.md` — историческая запись о реализации relationship vertical slice.
   `Отчёт защиты тестовой инфраструктуры — 2026-12-27.md` — отчёт о защите тестового окружения и URL (Uniform Resource Locator — адрес ресурса в сети) guard.
   `Отчёт завершения тестирования и усиления Relationship Service — 2026-12-27.md` — фактические результаты полного backend-прогона и исправления relationship service.
  `Отчёт реализации typed providers Crystal Platform — 2026-12-27.md` — результаты подключения typed relations CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks и миграции tenant policies.
   `Отчёт реализации Lifecycle отношений Crystal Platform — 2026-12-28.md` — реализация delete lifecycle, policies, snapshots и tombstones.
   `Отчёт реализации Archive Restore Crystal Platform — 2026-12-28.md` — контракт и фактическая реализация Archive/Restore для пяти CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks-сущностей, UI (User Interface — пользовательский интерфейс) и результаты проверок.
   Все отчёты являются историческими записями; актуальный статус и план фиксируются в разделах 3–4 настоящего документа.

### Продуктовые требования и документация

9. `Instructions.md` — требования к CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) как одному из продуктов Crystal Platform. Не распространяет CRM-специфику (Customer Relationship Management — система управления взаимоотношениями с клиентами) на Platform Core и другие продукты.
10. `documentation/` и корневой `README.md` — обзорная и пользовательская документация. Они должны отражать утверждённую архитектуру и подтверждённое состояние, но не заменяют технические спецификации.

Если документы расходятся, соблюдай обязательные правила `AGENTS.md`, утверждённые решения архитектуры и специализированные спецификации. Фактическое состояние устанавливай по локальному коду, миграциям и проверкам. Последовательность задач бери из раздела 4. Не считай исторические отчёты или старые планы подтверждением текущего состояния.

Архив в `_archive/2026-12-27/` сохраняет историю, но не содержит действующих инструкций.

## 2. Утверждённая целевая архитектура

Crystal — единая взаимосвязанная бизнес-экосистема. Организация самостоятельно определяет, какие продукты подключены и какие взаимодействия между ними разрешены.

- Platform Core отвечает за глобальную идентичность, аутентификацию, организации, членство, общую авторизацию, реестр продуктов, жизненный цикл, конфигурацию, аудит и общие механизмы взаимодействия.
- CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами), Задачи/Проекты, WMS (Warehouse Management System — система управления складом), MES (Manufacturing Execution System — система управления производственными операциями), ERP (Enterprise Resource Planning — система планирования ресурсов предприятия) и будущие решения — самостоятельные бизнес-продукты.
- Исходная физическая архитектура приложения — модульный монолит.
- Каждый продукт владеет собственными бизнес-сущностями, данными и правилами.
- Продукты взаимодействуют через публичные контракты, типизированные отношения и события. Прямой доступ к внутренним таблицам другого продукта запрещён.
- В основном Backend исполняются только доверенные поставляемые модули. Сторонний исполняемый код должен быть изолирован.
- Отключение продукта не удаляет его данные или историю отношений.
- Микросервисы вводятся только при подтверждённой необходимости.

### Целевая модель баз данных

- Platform Core DB (Database — база данных) хранит глобальные учётные записи, аутентификацию, организации, членство, общую авторизацию и платформенный реестр.
- Для каждой организации предусматривается отдельная Tenant DB (Database — база данных) с бизнес-данными её подключённых продуктов. База выделяется организации, а не каждому сотруднику.
- Базы организаций размещаются на управляемых PostgreSQL-кластерах; отдельный PostgreSQL-инстанс на каждую организацию не требуется.
- Tenant Database Manager должен обеспечивать реестр размещения, проверенную маршрутизацию, повторное использование пулов подключений, provisioning, миграции, резервное копирование, восстановление и перенос между кластерами.
- Между разными базами нет обычных PostgreSQL FK (Foreign Key — внешний ключ, связывающий записи таблиц). Межпродуктовые связи используют Entity Reference, публичные providers и события.
- Это целевое состояние, а не текущая реализация. Сейчас Backend использует одно подключение PostgreSQL через `CRYSTAL_DATABASE_URL` и логическую tenant-изоляцию.

Подробности находятся в разделе 5.4 `Архитектура ядра Crystal Platform.md` и в пользовательской статье «Архитектура БД платформы».

## 3. Подтверждённое состояние на 28.12.2026

### 3.1. Платформенная основа

- Backend: FastAPI, SQLAlchemy async, PostgreSQL, Alembic.
- Frontend: Vue 3, TypeScript, Pinia, Vue Router, PrimeVue 4.
- Текущая структура — модульный монолит.
- Platform Core в целевом составе ещё не выделен полностью в самостоятельную подсистему: Identity/Organizations/Memberships/Authorization реализованы в текущем модуле `identity_access`.
- Tenant-изоляция сейчас логическая: один Engine/пул на `CRYSTAL_DATABASE_URL`, tenant-aware запросы и ограничения.
- Tenant Database Manager, маршрутизация по отдельным базам организаций и provisioning не реализованы.
- Product Registry v1 реализован для встроенных CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) и Tasks: trusted manifests, dependency/version validation, entitlement, installation/activation lifecycle, tenant availability API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и Backend product guards. Динамический UI-каталог (User Interface — пользовательский интерфейс) и независимое управление модулями ещё не реализованы.
- Transactional Outbox/Inbox и DB-backed (Database — база данных) worker реализованы в модуле `backend/app/modules/events/`; worker запускается в FastAPI lifespan и периодически выполняет retention purge. Production consumers пока не подключены.

### 3.2. Межпродуктовые отношения

В локальном рабочем дереве реализован backend-срез универсальных межпродуктовых отношений для текущих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks-связей:

- модуль `backend/app/modules/relationships/` с definitions, моделями, provider contracts, схемами и сервисом;
- API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) `/relationships`, каталог definitions и управление tenant policy;
- миграции `0024_product_relationships.py`–`0031_product_registry.py`; текущий Alembic head — `0031_product_registry`;
- typed providers для `tasks.task_deal_context`, Deal↔Company/Contact/Lead, Task↔Company/Contact/Lead, Company↔Contact через `ContactCompanyLink`, а также Lead↔Company/Contact;
- typed-провайдеры используют публичные query-функции продуктовых сервисов; relationship service не выполняет JOIN чужих продуктовых таблиц;
- typed FK (Foreign Key — внешний ключ, связывающий записи таблиц) и `ContactCompanyLink` остаются источниками истины; эти отношения не копируются в `product_relationships`;
- generic relation `tasks.task_related_to_deal` хранит только дополнительную связь;
- новые и существующие организации получают включённые typed policies; generic policy остаётся выключенной до явного включения;
- Vue `RelationshipPanel` подключён к карточкам Deal, Task, Company, Contact и Lead; показывает typed/generic связи, каталог доступных definitions, lifecycle history, tombstone state и допустимое восстановление generic-связи;
- список отношений объединяет typed и generic storage, учитывает direction, relation_code, policy и права на обе стороны.

**Важные ограничения:**

- миграции 0024–0031 применялись тестовой инфраструктурой только к изолированной `crystal_crm_test`; migration 0031 backfill-ит CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks для существующих организаций. Основная `crystal_crm` не проверялась и не изменялась;
- lifecycle физического удаления Company, Contact, Lead, Deal и Task реализован: source/target policies, typed/generic lifecycle events, generic tombstones, allowlist snapshots, endpoint locks, публичная история и retention/purge;
- Archive/Restore реализован для всех пяти сущностей: archived_at/archived_by, идемпотентные API-команды (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), аудит, блокировка изменения основных полей и создания новых связей, скрытие из обычных списков, include_archived, сохранение typed/generic связей и восстановление без потери отношений;
- Публичный typed/generic lifecycle history API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), tenant-scoped tombstone previews и UI (User Interface — пользовательский интерфейс) истории реализованы; bounded retention/purge service подключён к периодическому циклу worker этапа 5; Transactional Outbox/Inbox и worker реализованы;
- Динамический `RelationshipPanel` подключён к карточкам Deal, Task, Company, Contact и Lead; каталог строится из definitions активных продуктов, а создание generic-связей и изменение tenant policy учитывают серверные capabilities и права пользователя;
- Product Registry v1 и регистрация trusted providers реализованы; каталог содержит встроенные CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) и Tasks. Динамический UI-каталог (User Interface — пользовательский интерфейс) отношений реализован этапом 7. Независимое управление модулями остаётся отдельной последующей задачей.

### 3.3. Graphify и состояние рабочего дерева

- Локальный Git HEAD на финальной проверке: `c2c908164a7fb717c3c68ad5ea019626c0e40e9e`, commit message: «Product Registry и управление доступностью продуктов». Этот commit уже существовал; новый commit в рамках проверки не создавался.
- После обновления Graphify snapshot совпадает с локальным HEAD `c2c908164a7fb717c3c68ad5ea019626c0e40e9e`.
- Graphify подтвердил call edges `require_product()` из CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) endpoints, обращение Relationship Service к provider registry и наличие migration backfill test. Результаты графа проверены чтением исходников и полным Backend suite.
- На момент проверки commit `c2c9081` рабочее дерево было чистым. После этого добавлены отчёт этапа 6 и актуализация статусной документации; эти изменения оставлены незакоммиченными.

### 3.4. Последние проверки межпродуктового среза

- Исторические сбои relationship-тестов (конфликт slug, deadlock cleanup и ошибка отсутствующей таблицы) после защиты тестовой инфраструктуры не воспроизводятся.
- Полный последовательный backend Pytest после подключения typed providers и миграции 0025: **112 passed, 1 warning in 118.69s**.
- Изолированный `tests/test_relationships.py` после lifecycle — **18 passed**.
- Изолированный `tests/test_migrations.py` после миграции 0027 — **5 passed**; `tests/test_entity_archive.py` — **6 passed**.
- Ruff check/format — успешно; mypy — успешно, 12 source files.
- Полный последовательный backend Pytest после миграции 0030 и реализации Outbox/Inbox (этап 5): **138 passed, 1 warning in 238.76s**.
- Изолированный events + migrations прогон этапа 5: **12 passed**.
- Полный последовательный backend Pytest после Product Registry и миграции 0031 (этап 6): **146 passed, 1 warning in 245.57s**.
- Ruff check: успешно; Ruff format --check: 162 files; mypy: успешно, 105 source files; compileall: успешно; Alembic head: `0031_product_registry`; `git diff --check`: успешно.
- Единственное предупреждение полного прогона этапа 6 — StarletteDeprecationWarning об использовании `httpx` с `starlette.testclient`; оно не относится к Product Registry.

### 3.5. Защита тестовой инфраструктуры

- В `backend/tests/conftest.py` добавлена fail-closed проверка адреса тестовой БД до импорта приложения и выполнения фикстур.
- Разрешён только локальный PostgreSQL через `postgresql+asyncpg`, имя БД строго `crystal_crm_test`, окружение приложения — `local` или `test`.
- Явный `CRYSTAL_TEST_DATABASE_URL` проходит ту же проверку; fallback от `CRYSTAL_DATABASE_URL` заменяет имя БД и затем валидирует итоговый URL (Uniform Resource Locator — адрес ресурса в сети).
- Добавлена межпроцессная блокировка на всю сессию Pytest: Windows использует `msvcrt`, POSIX — `fcntl`; миграции выполняются только после получения блокировки.
- Очистка после теста находится в `finally`; освобождение Engine и сброс rate limits выполняются даже при ошибке очистки.
- Ruff, форматирование, compileall, mypy и URL-валидатор (Uniform Resource Locator — адрес ресурса в сети) прошли.
- Пользователь разрешил полный последовательный прогон и автоматическую очистку исключительно `crystal_crm_test`.
- Alembic upgrade до head 0030 и cleanup фикстур успешно отработали в `crystal_crm_test`; основная `crystal_crm` не затрагивалась.
- Основная база `crystal_crm` не очищалась, не пересоздавалась и не изменялась.
- Межпроцессная блокировка предотвращает пересечение независимых Pytest-процессов, использующих этот `conftest.py`. Внешние ручные процессы Alembic в неё не входят.

Подробный отчёт: `Отчёт защиты тестовой инфраструктуры — 2026-12-27.md`.

## 4. Актуальный план работ

Порядок ниже отражает фактический статус на момент актуализации. Уже существующие компоненты не создавать повторно.

### [x] Этап 1. Восстановить воспроизводимые проверки — выполнен

1. [x] Проверить состояние `crystal_crm_test`: локальная тестовая БД существует; после полного прогона схема обновлена до миграции 0025, fixture-механизм очищает прикладные таблицы между тестами.
2. [x] Защитить URL (Uniform Resource Locator — адрес ресурса в сети): тесты принимают только локальную БД `crystal_crm_test` и только окружение `local` или `test`.
3. [x] Добавить межпроцессную блокировку всей сессии Pytest, включая Alembic migration tests и cleanup.
4. [x] Обеспечить освобождение Engine и сброс rate limits при ошибке очистки.
5. [x] Проверить качество изменений: Ruff, форматирование, compileall, mypy; Pytest collection — 105 тестов.
6. [x] Выполнить контрольный последовательный прогон с разрешёнными миграциями и очисткой только `crystal_crm_test`.
7. [x] Исправить фактически обнаруженные ошибки, расширить проверки и зафиксировать baseline всего backend: 112 passed.

**Критерий завершения:** выполнен. Полный последовательный backend suite воспроизводимо проходит с безопасной блокировкой тестовой БД.

### [x] Этап 2. Закрыть пробелы тестирования Relationship Service — выполнен

- [x] Конкурентная защита от дублей и проверка конечной кратности с advisory transaction locks.
- [x] Фильтрация по relation_code.
- [x] Пагинация объединённого typed/generic списка с общим total.
- [x] Проверки прав чтения и управления на обе стороны отношения.
- [x] Tenant isolation и default deny при отсутствии policy.
- [x] Soft delete и повторное создание связи.
- [x] Транзакционный rollback при сбое аудита и отсутствие частичной записи.
- [x] Изолированный запуск relationship suite: 13 passed.

**Критерий завершения:** выполнен. Полный backend suite: 112 passed; relationship suite: 13 passed.

### [x] Этап 3. Расширить typed providers — выполнен

- [x] Deal ↔ Company, Contact, Lead.
- [x] Task ↔ Company, Contact, Lead.
- [x] Company ↔ Contact через `ContactCompanyLink`.
- [x] Добавлены typed definitions для Lead ↔ Company/Contact, поскольку Lead также хранит эти связи как tenant-scoped FK (Foreign Key — внешний ключ, связывающий записи таблиц).
- [x] Реализации providers используют публичные query-функции продуктовых сервисов; relationship service не JOIN-ит внутренние таблицы продуктов.
- [x] Добавлена миграция 0025 и seed typed policies для существующих организаций; регистрация новых организаций создаёт полный набор typed policies.
- [x] Добавлен интеграционный тест, подтверждающий чтение связей с обеих сторон и отсутствие дублирования в `product_relationships`.

**Критерий завершения:** выполнен. `tests/test_relationships.py` — 13 passed; полный backend suite — 112 passed.

### [x] Этап 4. Lifecycle отношений и объектов — выполнен для текущих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks endpoints

- [x] Добавить отдельные `source_delete_policy` и `target_delete_policy` в trusted definitions.
- [x] Реализовать `RESTRICT`, `PRESERVE_TOMBSTONE` и `DETACH` для generic relations; typed FK (Foreign Key — внешний ключ, связывающий записи таблиц)/link relations сохраняют lifecycle history через provider contract.
- [x] Добавить `relationship_lifecycle_events` с версией snapshot, allowlist, reason, actor, timestamp и endpoint identities.
- [x] Реализовать snapshot allowlist версии 1: идентичность endpoint и `display_name`, без PII (Personally Identifiable Information — сведения, позволяющие идентифицировать человека)/секретных полей.
- [x] Подключить lifecycle перед физическим удалением Company, Contact, Lead, Deal и Task.
- [x] Сериализовать конкурентное создание generic relationship и физическое удаление endpoint через provider locks.
- [x] Добавить tombstone preview для generic `PRESERVE_TOMBSTONE`.
- [x] Проверить RESTRICT rollback, PRESERVE_TOMBSTONE, DETACH, typed history, allowlist и гонку создания/удаления.
- [x] Согласовать и реализовать archive/restore контракт сущностей отдельно от физического удаления.
- [x] Добавить archived_at/archived_by для Company, Contact, Lead, Deal и Task; миграция 0027 с downgrade guard.
- [x] Добавить idempotent archive/restore API-команды (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), row locks и audit events в транзакции доменного сервиса.
- [x] Сохранять typed FK (Foreign Key — внешний ключ, связывающий записи таблиц), ContactCompanyLink и generic relationships без detach/tombstone при архивировании; возвращать lifecycle_state=archived в previews.
- [x] Запретить изменение основных полей и создание новых typed/generic связей с архивными endpoints.
- [x] Скрывать архивные объекты из обычных списков; поддержать include_archived и действия Archive/Restore в интерфейсе.
- [x] Добавить публичное чтение typed/generic lifecycle history с tenant isolation, проверкой доступа к обеим сторонам и безопасными tombstone previews.
- [x] Добавить API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) восстановления generic relationship только после восстановления обоих endpoint, проверки версии definition, policy, duplicate и cardinality.
- [x] Отобразить историю typed/generic отношений и состояние tombstones в `RelationshipPanel`.
- [x] Добавить retention policy: срок хранения истории — 2555 дней (7 лет), настраивается `CRYSTAL_RELATIONSHIP_HISTORY_RETENTION_DAYS`; размер пакета — 500, настраивается `CRYSTAL_RELATIONSHIP_RETENTION_BATCH_SIZE`.
- [x] Реализовать bounded purge с `FOR UPDATE SKIP LOCKED`: удалять просроченные lifecycle events и soft-deleted generic rows; не удалять активные `PRESERVE_TOMBSTONE` relationships, пока tombstone нужен для живой связи.
- [x] Добавить индексы для пакетной очистки и миграцию 0029.
- [x] Проверить retention window, сохранение активного tombstone, удаление просроченной DETACH-записи, tenant isolation истории и восстановление generic связи.
- [x] Подключить периодический запуск retention service к платформенному worker этапа 5.

**Текущая проверка:** полный последовательный backend suite — **131 passed, 1 warning in 170.74s**; relationship + retention — **24 passed**. Ruff check/format, mypy (91 source files), frontend type-check/lint прошли. Миграции и cleanup — только `crystal_crm_test`; основная `crystal_crm` не изменялась.

**Критерий завершения этапа 4:** lifecycle контракт, archive/restore, публичная история, восстановление generic relationship и bounded retention/purge реализованы. Периодический запуск purge подключён в рамках этапа 5.

Итоговый отчёт: [Отчёт завершения этапа 4 Crystal Platform — 2026-12-28](Отчёт%20завершения%20этапа%204%20Crystal%20Platform%20—%202026-12-28.md).

### [x] Этап 5. Transactional Outbox/Inbox — выполнен

**Результат:** отдельный платформенный модуль событий и DB-backed (Database — база данных) worker реализованы. Outbox не заменяет AuditLog; внешняя брокерная система и фиктивная событийная шина не вводились.

- [x] Версионированный EventEnvelope: event_id, tenant_id, event_type, schema_version, occurred_at, producer, correlation_id, causation_id, payload.
- [x] Таблица `outbox_events`: запись события выполняется в той же SQLAlchemy-транзакции, что и бизнес-изменение; helper не делает commit.
- [x] Таблицы `event_deliveries`, `event_delivery_attempts` и `inbox_messages`; миграция `0030_transactional_outbox_inbox`.
- [x] Trusted consumer registry: подписка на конкретные event_type; неизвестные и незарегистрированные consumers не исполняются.
- [x] Пакетное распределение событий и резервирование доставок через `FOR UPDATE SKIP LOCKED`.
- [x] Lease для зависших processing deliveries; истёкшая аренда фиксируется в журнале попыток.
- [x] Экспоненциальная задержка retry, максимальное число попыток, dead-letter и контролируемое повторное воспроизведение.
- [x] Inbox с UNIQUE `(consumer_code, event_id)`; inbox marker, handler side effects и delivery ACK фиксируются одной транзакцией.
- [x] Успешно обработанное событие не выполняется повторно при redelivery или replay.
- [x] Worker запускается и штатно останавливается в FastAPI lifespan; несколько процессов используют общую БД и конкурентно делят работу через SKIP LOCKED.
- [x] Worker по расписанию запускает `purge_configured_relationship_data()` из этапа 4.
- [x] Добавлены structured logs, счётчики результатов цикла, агрегирование delivery status и неизменяемая история попыток.
- [x] Добавлены события для `crm.deal.won`, `tasks.task.completed`, `entity.archived`, `entity.restored`, `entity.deleted`, `relationship.created` и `relationship.deleted`.

**Границы текущей реализации:** Product Registry v1 для CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks реализован на этапе 6, но production consumers Outbox/Inbox пока не зарегистрированы: реальные продуктовые обработчики появятся вместе с последующими сценариями. Инфраструктура проверена тестовыми consumers; публикация и хранение событий работают. Текущий worker опрашивает PostgreSQL напрямую, без Redis/Celery broker.

**Проверки:** полный backend suite — **138 passed, 1 warning in 238.76s**; events + migrations — **12 passed**; Ruff check/format, compileall, mypy (97 source files) и `git diff --check` прошли.

Итоговый отчёт: [Отчёт реализации этапа 5 Crystal Platform — 2026-12-28](Отчёт%20реализации%20этапа%205%20Crystal%20Platform%20—%202026-12-28.md).

### [x] Этап 6. Product Registry, manifest и доступность продуктов — выполнен

- [x] Создать декларативный ProductManifest: product/module codes, версии, Platform API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) compatibility, зависимости, permissions, capabilities, events, navigation, configuration schema, data ownership и relationship definitions.
- [x] Зарегистрировать встроенные manifests CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) и Tasks; валидировать semver, Platform API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), граф зависимостей, циклы, уникальность module/relation codes и наличие providers для обеих сторон отношений.
- [x] Разделить declarative manifest и trusted runtime registration; providers регистрируются только кодом приложения, внешний исполняемый код не загружается.
- [x] Перенести definitions текущих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks relationships в ProductManifest и подключить runtime providers через Product Registry.
- [x] Создать tenant entitlement, installation и configuration storage; сохранять manifest version и SHA-256 digest.
- [x] Разделить право использования, установку и активацию; реализовать install/activate/disable, внутренние suspend/resume и grant/revoke entitlement.
- [x] Проверять обязательные product dependencies при установке/активации, блокировать отключение продукта с установленными зависимостями.
- [x] Встроить `require_product` в CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и проверку обеих сторон отношений; disabled/suspended/revoked/expired entitlement не допускает бизнес-операции.
- [x] Сохранять бизнес-данные при отключении; не выполнять автоматическое удаление записей или связей.
- [x] Автоматически активировать CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks новым организациям; migration 0031 backfill-ит существующие организации без изменения бизнес-данных.
- [x] Предоставить catalog, organization availability, lifecycle и configuration API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) с tenant context и product permissions.
- [x] Проверить dependency graph, lifecycle, entitlement revoke/cascade suspension, сохранение данных, member permissions, tenant isolation и migration backfill.
- [x] Добавить migration `0031_product_registry` с downgrade guard; миграции и тесты выполнялись только на `crystal_crm_test`.

**Границы v1:** каталог содержит только поставляемые CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) и Tasks; entitlement управляется внутренним платформенным сервисом, billing/subscription integration не входит в этот этап; modules объявлены в manifest, но отдельное включение модулей пока не предоставляется; динамический UI-каталог (User Interface — пользовательский интерфейс) отношений реализован этапом 7.

**Проверки:** полный последовательный backend suite — **146 passed, 1 warning in 245.57s**; Ruff check и format — успешно (162 files); mypy — успешно (105 source files); compileall — успешно; Alembic head — `0031_product_registry`; `git diff --check` — успешно.

Итоговый отчёт: [Отчёт реализации этапа 6 Crystal Platform — 2026-12-28](Отчёт%20реализации%20этапа%206%20Crystal%20Platform%20—%202026-12-28.md).

### [x] Этап 7. Динамический каталог отношений в интерфейсе — выполнен

- [x] Перевести `RelationshipPanel` с фиксированной пары Task↔Deal на каталог definitions, получаемый для текущего Entity Reference.
- [x] Отображать typed и generic отношения раздельно; typed-связи остаются read-only в универсальном каталоге и продолжают изменяться через профильные поля/механизмы продуктов.
- [x] Для generic definitions показывать доступные действия только при активных продуктах, включённой tenant policy и capability `can_manage` для обеих сторон.
- [x] Возвращать из API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) `can_manage` и `can_manage_policy`, вычисленные Backend по правам пользователя и возможностям providers; не дублировать модель авторизации на Frontend.
- [x] Разрешать включение tenant policy только при `can_manage_policy`; typed policies не предлагают переключение.
- [x] Подключить динамическую панель к карточкам Company, Contact, Lead, Deal и Task.
- [x] Сохранить историю lifecycle, tombstone state, archive notice и восстановление generic-связи при доступности операции.
- [x] Использовать только локальный allowlist route_key и EntitySelect adapters; произвольные URL (Uniform Resource Locator — адрес ресурса в сети)/маршруты из Backend не исполняются.
- [x] Сохранить существующие поля карточек, API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и специализированное управление typed Contact↔Company.

**Проверки:** `tests/test_relationships.py` — 21 passed; Frontend type-check, lint и production build — успешно; Ruff check/format и mypy изменённых Backend-модулей — успешно. Production build сформирован в `backend/dist/`. Полный Backend suite на этом этапе не запускался.

Итоговый отчёт: [Отчёт реализации этапа 7 Crystal Platform — 2026-12-28](Отчёт%20реализации%20этапа%207%20Crystal%20Platform%20—%202026-12-28.md).

### [x] Этап 8. Проверка на третьем продукте — выполнен

Подключён изолированный тестовый provider WMS (Warehouse Management System — система управления складом)/склада. Проверка выполнена без импорта внутренних ORM-моделей (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks и без изменения чужих таблиц.

- [x] Зарегистрировать тестовый WMS (Warehouse Management System — система управления складом) manifest и два provider-типа: `warehouse` и `product`; регистрация существует только на время теста и удаляется после него.
- [x] Проверить четыре generic definitions: Склад ↔ Компания, Склад ↔ Сделка, Склад ↔ Контакт, Товар ↔ Сделка.
- [x] Проверить entitlement, установку и активацию WMS (Warehouse Management System — система управления складом) через Product Registry; WMS (Warehouse Management System — система управления складом) не предоставляется организациям по умолчанию.
- [x] Проверить default deny для tenant policy, явное включение политики и вычисление provider capabilities.
- [x] Проверить создание, двустороннее чтение и удаление generic-связей через общий Relationship Service.
- [x] Проверить archive/restore состояния endpoint: существующая связь сохраняется, новые связи с архивным endpoint блокируются.
- [x] Проверить физическое удаление WMS (Warehouse Management System — система управления складом) endpoint с PRESERVE_TOMBSTONE, безопасный snapshot и восстановление связи после восстановления endpoint.
- [x] Проверить изоляцию тестового provider от production runtime: WMS (Warehouse Management System — система управления складом) не добавлен в штатную регистрацию встроенных продуктов, отдельные таблицы и миграции не создавались.

**Границы прототипа:** это архитектурный тестовый provider, а не готовый WMS-продукт (Warehouse Management System — система управления складом). Его fixture-хранилище существует только в процессе Pytest; API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) складского учёта, постоянные WMS-модели (Warehouse Management System — система управления складом), Frontend и production-регистрация не входят в этап 8. Физическая архитектура остаётся модульным монолитом: отдельный Backend-контекст WMS (Warehouse Management System — система управления складом) проверяется через независимый provider-контракт, без выделения отдельного процесса или микросервиса.

**Проверки:** `tests/test_warehouse_relationships.py` — 7 passed; полный Backend suite — **155 passed, 1 warning in 263.63s**. Ruff check/format для новых тестовых файлов и mypy для Relationship/Product Registry и WMS (Warehouse Management System — система управления складом) test provider — успешно. Единственное предупреждение полного прогона — StarletteDeprecationWarning о связке httpx и starlette.testclient; к WMS (Warehouse Management System — система управления складом) provider не относится.

Итоговый отчёт: [Отчёт реализации этапа 8 Crystal Platform — 2026-12-28](Отчёт%20реализации%20этапа%208%20Crystal%20Platform%20—%202026-12-28.md).

### Tenant Database Manager — проектирование начато

- [x] Изучить утверждённую архитектуру (разделы 2.3 и 5.3–5.4), Work-Order и фактическую реализацию Backend.
- [x] Исследовать через Graphify database/session factories, TenantContext, API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) dependencies, Product Registry, Alembic, ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) metadata, Event Worker и Membership lifecycle.
- [x] Подготовить технический проект v0.1: владение Core/Tenant данными, реестр размещения, безопасная маршрутизация, pool manager, provisioning, отдельные migration domains, события, backup/restore, tenant move и переход с legacy DB (Database — база данных).
- [ ] Согласовать таблицу владения сущностями, межбазовые процессы и эксплуатационные параметры.
- [ ] После согласования приступить к TDM (Tenant Database Manager — менеджер баз данных организаций)-1: разделение Core/Tenant metadata и migration domains без переноса production данных.

Документ: [Проект Tenant Database Manager Crystal Platform.md](../../Проект%20Tenant%20Database%20Manager%20Crystal%20Platform.md).

**Статус:** проектирование начато; реализация TDM (Tenant Database Manager — менеджер баз данных организаций), изменение схем БД и применение миграций не выполнялись.

## 5. Архитектурные ограничения

- Не добавлять отдельные FK (Foreign Key — внешний ключ, связывающий записи таблиц) для каждого нового сценария без анализа доменной семантики.
- Не превращать все FK (Foreign Key — внешний ключ, связывающий записи таблиц) в полиморфные ссылки.
- Не дублировать одну связь одновременно в typed FK (Foreign Key — внешний ключ, связывающий записи таблиц)/link-table и generic store.
- Не разрешать прямой доступ к таблицам другого продукта.
- Не считать Entity Reference или факт связи основанием для доступа.
- Не удалять данные и отношения при отключении продукта.
- Не подменять Outbox журналом аудита.
- Не менять схему БД без миграции и тестов.
- Не применять миграции, не очищать и не пересоздавать базы без отдельного разрешения.
- Не анализировать `node_modules`; Vite не изучать без прямого указания.

## 6. Обновление этого реестра

После завершения значимого этапа:
1. обнови статус в разделе 3;
2. перемести завершённые пункты раздела 4 в подтверждённое состояние и опиши оставшиеся задачи;
3. добавь ссылки на отчёт и специализированную спецификацию;
4. укажи commit SHA только после фактической проверки Git;
5. отдели результаты тестов от проверок, которые не запускались или завершились ошибкой.

## 7. Архив

В `_archive/2026-12-27/` сохранены заменённые или дублирующие документы: внешний исследовательский отчёт, прежние рекомендации, SQL (Structured Query Language — язык запросов к реляционным базам данных) preflight, старые планы Membership/tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц), предварительный план исправлений архитектуры и промежуточные спецификации миграций 0019–0022.

Архив сохраняет историю и не является источником текущих требований.
