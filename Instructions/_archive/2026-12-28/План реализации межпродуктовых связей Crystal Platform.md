# План реализации универсальных межпродуктовых связей Crystal Platform

**Дата актуализации:** 28.12.2026
**Основание:** утверждённая архитектура ядра и техническая спецификация универсальных межпродуктовых связей версии 0.3.
**Статус:** этапы 1–5 реализованы для текущих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks endpoints. Этап 5 включает Transactional Outbox/Inbox, DB-backed (Database — база данных) worker, retry/dead-letter, consumer idempotency, replay и периодический retention purge. Production consumers подключаются по мере появления реальных продуктовых сценариев.

## 1. Цель и границы

Механизм должен позволять подключённым продуктам объявлять и предоставлять типизированные отношения между своими объектами, отображать их с обеих сторон и проверять полномочия пользователя на каждый endpoint.

Используется гибридная модель:

- обязательные и фиксированные доменные связи остаются в typed FK (Foreign Key — внешний ключ, связывающий записи таблиц);
- специализированные link-таблицы остаются у продукта-владельца;
- существующие связи подключаются к общему API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) через Relationship Providers без копирования данных;
- дополнительные гибкие отношения хранятся в `product_relationships`;
- разрешения организации на типы взаимодействия задаются явно; отсутствие policy означает DENY;
- Entity Reference содержит tenant/product/type/id (Identifier — идентификатор объекта или записи), при этом tenant берётся только из проверенного TenantContext;
- наличие отношения не предоставляет право читать endpoint;
- отключение продукта не удаляет данные и историю отношений.

Первый вертикальный сценарий использует:
- typed `tasks.task_deal_context` — существующий `Task.deal_id`, Deal 0..N Tasks, Task 0..1 Deal;
- generic `tasks.task_related_to_deal` — дополнительное N:M отношение в `product_relationships`.

**Не переносить `Task.deal_id` в generic store и не дублировать одну семантическую связь в двух местах.**

В первый вертикальный срез не входят Product Registry, произвольные плагины, marketplace, межорганизационные отношения, полный Outbox/Inbox worker и переход всех существующих FK (Foreign Key — внешний ключ, связывающий записи таблиц) на универсальное хранилище.

## 2. Подтверждённое состояние реализации

| Компонент | Состояние | Примечание |
|---|---|---|
| Relationship module | Реализован | definitions, models, schemas, providers, service |
| ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) | Реализован | ProductRelationship, TenantRelationshipPolicy |
| Миграция 0024 | Реализована и проверена | Применена только в crystal_crm_test |
| Миграция 0025 | Реализована и проверена | Seed typed policies для существующих организаций; downgrade guard |
| Миграция 0026 | Реализована и проверена | Журнал lifecycle-событий; downgrade guard при наличии истории |
| Миграция 0030 | Реализована и проверена | Outbox, EventDelivery, EventDeliveryAttempt, Inbox; downgrade guard при наличии событий |
| Typed provider Task↔Deal | Реализован | Читает существующий Task.deal_id |
| Typed providers Deal/Task↔Company/Contact/Lead | Реализованы | Читают существующие FK (Foreign Key — внешний ключ, связывающий записи таблиц) через публичные query-функции продуктовых сервисов |
| Typed provider Company↔Contact | Реализован | Использует ContactCompanyLink |
| Typed providers Lead↔Company/Contact | Реализованы | Используют существующие Lead FK (Foreign Key — внешний ключ, связывающий записи таблиц) |
| Generic Task↔Deal | Реализован | Дополнительное отношение хранится отдельно |
| API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и policy endpoints | Реализованы | GET/POST/DELETE relationships, definitions и policies |
| Проверка tenant и permissions | Реализована | Проверяются обе стороны отношения; отсутствующая policy означает DENY |
| RelationshipPanel | Реализована | Подключена к карточкам Deal и Task |
| Generic relation filtering | Реализовано | Коды выбираются из definitions с учётом объекта и направления |
| Lifecycle endpoints | Реализованы | Физическое удаление, Archive/Restore, typed/generic history, tombstones, restore guards и bounded retention/purge |
| Outbox/Inbox и worker | Реализованы | Transactional Outbox, EventDelivery, EventDeliveryAttempt, Inbox, DB-backed (Database — база данных) worker, retry/dead-letter и replay |
| Product Registry adapter | Не реализован | Зависит от появления Product Registry |
| Динамический UI-каталог (User Interface — пользовательский интерфейс) | Не реализован | Текущая панель ориентирована на Task↔Deal |
| Provider третьего продукта | Не реализован | Планируется проверка на WMS (Warehouse Management System — система управления складом) |

Точные локальные пути реализованных компонентов и результаты последней проверки указаны в отчётах `Отчёт реализации межпродуктовых связей — 2026-12-27.md`, `Отчёт завершения тестирования и усиления Relationship Service — 2026-12-27.md`, `Отчёт реализации typed providers Crystal Platform — 2026-12-27.md`, `Отчёт реализации Lifecycle отношений Crystal Platform — 2026-12-28.md` и в разделах 17–18 технической спецификации, а реализация Outbox/Inbox описана в разделе 21.

## 3. Предварительные проверки перед следующими изменениями

1. Проверить Git HEAD и working tree status. Не перезаписывать, не удалять и не сбрасывать существующие пользовательские изменения.
2. Сверить Graphify snapshot с локальным HEAD и отдельно определить, содержит ли индекс незакоммиченные/новые файлы.
3. Использовать Graphify как основной инструмент анализа зависимостей и влияния изменений. Для новых файлов, отсутствующих в индексе, дополнить анализ чтением локальных исходников.
4. Не анализировать `node_modules`; Vite не изучать и не изменять без прямого указания.
5. Перед тестами подтвердить, что конфигурация указывает именно на изолированную `crystal_crm_test`, а не на рабочую базу.
6. Не очищать, не пересоздавать базы и не применять миграции без отдельного разрешения.
7. Зафиксировать baseline Pytest, Ruff и mypy. Если тестовое окружение неисправно, не считать ошибки окружения доказательством ошибки бизнес-логики и не объявлять тесты пройденными.

Если Git или Graphify недоступны, зафиксировать границы проверки и продолжить только на основании подтверждённых локальных файлов.

## 4. Этап 1 — воспроизводимые тесты Relationship Service

**Статус: завершён.**

- В `backend/tests/conftest.py` добавлена fail-closed проверка: только локальный PostgreSQL `crystal_crm_test`, только `postgresql+asyncpg`, окружение `local/test`.
- Добавлена межпроцессная блокировка на всю сессию Pytest, включая Alembic migration tests и cleanup.
- Cleanup и dispose Engine защищены через `finally`.
- Пользователь разрешил миграции и автоматическую очистку исключительно `crystal_crm_test`.
- Миграции 0024/0025 применены в тестовой базе; основная `crystal_crm` не изменялась.
- Полный последовательный backend suite завершился результатом **112 passed, 1 warning in 118.69s**.

Исторические симптомы (конфликт slug, deadlock cleanup и ошибка отсутствующей таблицы) после защиты тестовой инфраструктуры не воспроизводятся.

**Критерий готовности:** выполнен. Полный backend suite воспроизводимо проходит на изолированной тестовой базе.

## 5. Этап 2 — расширение тестовой матрицы

**Статус: завершён.**

Покрыты и проверены:

1. Конкурентное создание отношений и соблюдение source/target cardinality.
2. Дубликаты активных отношений и повторное создание после soft delete.
3. Фильтрация по relation_code, product/type и направлению.
4. Пагинация объединённого typed/generic списка и корректный общий total.
5. Tenant mismatch и попытки подмены tenant.
6. Отсутствующая policy (DENY) и отключённая policy.
7. Проверка permissions на обоих endpoints отдельно для чтения и управления.
8. Сокрытие существования недоступного endpoint.
9. Валидация metadata allowlist.
10. Rollback без частичных relationship/audit записей.
11. Сохранение typed Task↔Deal без дублирования в generic store.
12. Soft delete и сохранение истории.
13. Двустороннее чтение всех подключённых typed CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks-связей и отсутствие typed-записей в generic store.

Результаты: `tests/test_relationships.py` — **13 passed**; `tests/test_migrations.py` — **3 passed**; полный backend suite — **112 passed, 1 warning**. Все миграции и cleanup выполнялись только в `crystal_crm_test`.

## 6. Этап 3 — typed providers текущих продуктов

**Статус: завершён для существующих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks-связей.**

Подключены к общему API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), с сохранением физических источников истины:

- Deal ↔ Company;
- Deal ↔ Contact;
- Deal ↔ Lead;
- Task ↔ Company;
- Task ↔ Contact;
- Task ↔ Lead;
- Company ↔ Contact через специализированную таблицу `ContactCompanyLink`;
- Lead ↔ Company и Contact через существующие FK (Foreign Key — внешний ключ, связывающий записи таблиц);
- Task ↔ Deal через существующий `Task.deal_id`.

Требования соблюдены:

- typed-связи не копируются в `product_relationships`;
- существующие FK (Foreign Key — внешний ключ, связывающий записи таблиц) не заменяются полиморфными ссылками;
- Relationship Service не выполняет JOIN внутренних таблиц чужих продуктов;
- providers используют публичные query-функции доменных сервисов;
- чтение отношений доступно с обеих сторон;
- каждый запрос учитывает tenant context, policy и права на оба endpoints.

UI (User Interface — пользовательский интерфейс) пока подключён к карточкам Deal и Task; динамический каталог для Company, Contact и Lead остаётся отдельной задачей.

## 7. Этап 4 — lifecycle отношений и endpoints

**Статус: lifecycle отношений и endpoints реализован; критерии этапа 4 закрыты.**

Реализовано:
- `RESTRICT` — блокирует удаление endpoint при активных защищённых generic relations и возвращает 409 без частичных изменений;
- `PRESERVE_TOMBSTONE` — сохраняет generic relation, помечает удалённую сторону и сохраняет минимальный snapshot;
- `DETACH` — soft-deletes generic relation, сохраняя исходную строку и lifecycle event;
- отдельные `source_delete_policy` и `target_delete_policy` в trusted definitions;
- `relationship_lifecycle_events` с relation code/version, endpoint identities, стороной удаления, policy, snapshot version, allowlist, reason, actor, timestamp и operation ID (Identifier — идентификатор объекта или записи);
- lifecycle hooks до физического удаления Company, Contact, Lead, Deal и Task;
- typed FK (Foreign Key — внешний ключ, связывающий записи таблиц) и `ContactCompanyLink` остаются источниками истины; provider сохраняет typed lifecycle event до FK (Foreign Key — внешний ключ, связывающий записи таблиц) `SET NULL/CASCADE`;
- provider locks сериализуют удаление endpoint с созданием generic relationship;
- migration 0026 с downgrade guard, который запрещает потерю сохранённых lifecycle events.

Archive/Restore:
- migration 0027 добавляет `archived_at` и `archived_by` для Company, Contact, Lead, Deal и Task; downgrade блокируется, если существуют архивные записи;
- `POST /{entity_id}/archive` и `POST /{entity_id}/restore` доступны через продуктовые API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) с manage permission;
- операции идемпотентны, сериализуются row lock и записывают audit event в той же транзакции;
- архивирование не вызывает `RESTRICT`, `PRESERVE_TOMBSTONE` или `DETACH`: все typed FK (Foreign Key — внешний ключ, связывающий записи таблиц), `ContactCompanyLink` и generic relations остаются без изменений;
- providers возвращают `lifecycle_state=archived`; новые связи и изменение основных полей архивного объекта запрещены;
- обычные списки скрывают архивные записи; `include_archived=true` включает их в выдачу;
- Frontend предоставляет общий ArchiveRestoreAction, переключатель отображения архивных объектов и архивный статус на relationship preview.

Проверено: полный последовательный backend suite — **131 passed, 1 warning in 170.74s**; отдельный relationship + retention прогон — **24 passed**. Ruff check/format, mypy (91 source files), frontend type-check/lint прошли. Миграции и cleanup выполнялись только в `crystal_crm_test`; основная `crystal_crm` не изменялась.

Публичная история и retention/purge:
- migration 0028 добавляет relationship_id к lifecycle event и индекс для безопасного восстановления generic-связи;
- `GET /relationship-lifecycle-history` возвращает typed/generic lifecycle history только в подтверждённом tenant context и при доступности обеих сторон; недоступные отношения скрываются целиком;
- tombstone preview использует только snapshot allowlist версии 1 и не раскрывает маршрут удалённого endpoint;
- `POST /relationships/{id}/restore` восстанавливает generic-связь только после восстановления обоих endpoint и повторной проверки policy, definition version, прав, дублей и cardinality;
- `RelationshipPanel` показывает историю typed/generic связей, удалённую сторону и доступное действие восстановления;
- migration 0029 добавляет индексы для retention-прохода;
- retention по умолчанию составляет 2555 дней (7 лет), пакет — 500 строк; значения настраиваются `CRYSTAL_RELATIONSHIP_HISTORY_RETENTION_DAYS` и `CRYSTAL_RELATIONSHIP_RETENTION_BATCH_SIZE`;
- `purge_configured_relationship_data()` запускает одну ограниченную порцию очистки в транзакции вызывающего процесса; `FOR UPDATE SKIP LOCKED` допускает несколько worker-процессов;
- активные generic `PRESERVE_TOMBSTONE` relationships не удаляются, пока tombstone нужен для живой связи; просроченные lifecycle events и soft-deleted generic rows очищаются пакетно;
- тесты проверяют tenant isolation, недоступные endpoint, restore guards, retention window, защиту активного tombstone и purge DETACH-записей.

Периодический запуск purge подключён к worker этапа 5. Отдельный scheduler и внешний broker не вводились.

## 8. [x] Этап 5 — Transactional Outbox/Inbox — выполнен

**Статус: реализован для платформенного event transport.** Outbox/Inbox — отдельная инфраструктура Platform Core, а не часть AuditLog.

- [x] EventEnvelope с tenant, producer, event type, schema version, timestamps, correlation/causation и JSON (JavaScript Object Notation — формат обмена структурированными данными) payload.
- [x] `outbox_events`: событие создаётся в той же транзакции, что и изменение сделки, задачи, сущности или generic relationship. Публикация не выполняет commit.
- [x] `event_deliveries`: отдельная доставка каждому зарегистрированному consumer.
- [x] `event_delivery_attempts`: неизменяемая история delivered/duplicate/retry/dead/lease_expired по номеру попытки и replay cycle.
- [x] `inbox_messages`: уникальность `(consumer_code, event_id)`.
- [x] Пакетное распределение и claim с `FOR UPDATE SKIP LOCKED`, ограниченным batch и lease.
- [x] Retry с экспоненциальным backoff, max attempts и dead-letter.
- [x] Replay dead delivery с новым replay cycle; существующий Inbox не позволяет повторно исполнить успешный side effect.
- [x] Handler side effects, Inbox insert и delivery ACK выполняются в одной транзакции.
- [x] Worker стартует в FastAPI lifespan и завершает цикл по stop event с ограниченным shutdown timeout.
- [x] Worker периодически запускает retention purge из этапа 4.
- [x] Structured logs, delivery status counters и журнал попыток обеспечивают эксплуатационную диагностику.
- [x] Domain publishers: `crm.deal.won`, `tasks.task.completed`, `entity.archived/restored/deleted`, `relationship.created/deleted`.
- [x] Migration `0030_transactional_outbox_inbox`; downgrade запрещён, если таблицы содержат события или доставки.

**Реализационные границы:** PostgreSQL используется как durable queue; отдельные Redis/Celery broker не добавлялись. Consumer registry содержит только доверенные обработчики из кода приложения. Production consumers пока не подключены, поскольку Product Registry и реальные межпродуктовые сценарии следующих этапов ещё не реализованы. Consumer lifecycle, retry и replay проверяются интеграционными тестами с тестовыми обработчиками.

**Проверки:** полный backend suite — **138 passed, 1 warning in 238.76s**; events + migrations — **12 passed**; Ruff check/format, compileall и mypy (97 source files) прошли. Подробности и изменённые файлы — в `Отчёт реализации этапа 5 Crystal Platform — 2026-12-28.md`.

## 9. Этап 6 — Product Registry и доступность продуктов

После реализации согласованного Product Registry:

- заменить ограниченный статический registry definitions/providers на регистрацию доверенных продуктовых контрактов;
- получать доступность продукта для организации из платформенного источника истины;
- связывать definitions с версиями manifest и lifecycle продукта;
- проверять совместимость версий контрактов;
- не создавать параллельный независимый каталог тех же определений.

До этого момента неизвестные relation_code должны отклоняться, а доступные определения остаются зарегистрированными в доверенном коде.

## 10. [x] Этап 7 — динамический интерфейс отношений — выполнен

Реализован динамический каталог отношений в `RelationshipPanel`:

- [x] Каталог совместимых отношений строится из Product Registry definitions для текущего Entity Reference.
- [x] Backend возвращает actor-specific `can_manage` и `can_manage_policy`; Frontend не дублирует модель авторизации.
- [x] Подписи и направление берутся из definition; typed и generic отношения визуально различаются.
- [x] Typed relations остаются read-only в универсальном каталоге и изменяются через продуктовые поля/специализированные контракты.
- [x] Навигация использует локальный allowlist `route_key`; выбор записей выполняется через локальные EntitySelect adapters.
- [x] Недоступные, архивные и удалённые endpoints отображаются с учётом lifecycle state; сохранены lifecycle history и generic restore.

- [x] Сохранить существующие поля карточек, API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и специализированное управление `ContactCompanyLink` без нарушения обратной совместимости.

**Проверки:** `tests/test_relationships.py` — 21 passed; Frontend type-check, lint и production build — успешно; Ruff check/format и mypy изменённых Backend-модулей — успешно. Полный Backend suite на этом этапе не запускался.

Отчёт: `Отчёт реализации этапа 7 Crystal Platform — 2026-12-28.md`.

## 11. Этап 8 — проверка расширяемости на третьем продукте

Подключить тестовый provider WMS (Warehouse Management System — система управления складом)/склада и проверить сценарий CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) ↔ WMS (Warehouse Management System — система управления складом):

- без импорта внутренних ORM-моделей (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks в общий сервис;
- без изменения таблиц чужого продукта;
- с проверкой tenant, product availability и permissions;
- с двусторонним чтением и контекстной навигацией;
- с тестами lifecycle и событий после внедрения соответствующих механизмов.

Это проверка контрактов и границ, а не требование немедленно реализовать полноценный складской продукт.

## 12. Связанные архитектурные задачи вне первого релиза отношений

Отдельно планируется переход от текущей общей PostgreSQL к целевой модели Platform Core DB (Database — база данных) + Tenant DB (Database — база данных) организаций. Для этого нужны Tenant Database Registry/Manager, маршрутизация по проверенному TenantContext, пул подключений, provisioning, миграционный оркестратор, резервирование и перенос tenant.

Эту инфраструктуру не смешивать с миграцией 0024 и не считать реализованной текущим Relationship Service. Между разными Tenant DB (Database — база данных) связи должны работать через Entity Reference, публичные providers и события, а не через PostgreSQL FK (Foreign Key — внешний ключ, связывающий записи таблиц).

## 13. Общие критерии завершения

Первый вертикальный срез CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)↔Tasks и текущий набор CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks typed providers подтверждены:

- typed Task↔Deal продолжает использовать `Task.deal_id`;
- generic Task↔Deal создаётся и читается с обеих сторон;
- Deal/Task↔Company/Contact/Lead, Company↔Contact и Lead↔Company/Contact читаются с обеих сторон через providers;
- нет дублирования одной связи в typed и generic storage;
- Relationship Service не выполняет прямые JOIN чужих продуктовых таблиц;
- все операции учитывают tenant, policy и права на оба endpoints;
- soft delete generic-отношений сохраняет историю;
- миграции 0024–0026 проверены в изолированной `crystal_crm_test`; основная база не изменялась;
- полный backend suite: 118 passed, 1 warning; relationship suite: 18 passed; migration suite: 4 passed;
- документация отражает фактические пути, ограничения и результаты.

Полная универсальная подсистема дополнительно требует завершения archive/restore и typed lifecycle history API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) в рамках этапа 4, затем Outbox/Inbox, Product Registry adapter, динамического UI-каталога (User Interface — пользовательский интерфейс) и проверки на третьем продукте.

## 14. Правило актуализации плана

После каждого завершённого этапа обновлять таблицу состояния в разделе 2, переносить завершённые пункты в подтверждённое состояние и фиксировать оставшиеся задачи. Commit SHA указывать только после фактической проверки Git. Результаты тестов, ошибки окружения и непроверенные предположения описывать раздельно.
