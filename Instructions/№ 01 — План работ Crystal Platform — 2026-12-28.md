# № 01 — Единый план работ Crystal Platform

**Дата актуализации:** 28.12.2026  
**Статус:** единственный актуальный план работ в корне `Instructions/`. Старые планы находятся в `Instructions/_archive/2026-12-28/`.

Документ объединяет подтверждённые результаты этапов 1–8 прежнего плана, проверенное состояние локального Backend/Frontend и незавершённые задачи платформы и продуктов.

## Как читать статусы

- **[x] Реализовано** — production-код найден в штатных модулях и подключён к соответствующему runtime/API/UI. Результат тестов указывается отдельно.
- **[~] Частично** — production-реализация существует, но покрывает не весь заявленный сценарий или не завершена интеграция.
- **[ ] Не реализовано** — кода нужной функции нет; документ/проект/тест не заменяет реализацию.
- **[?] Не подтверждено** — есть исторический отчёт или тест, но локальный код/фактическая среда не дают достаточного подтверждения.

Тесты — проверка production-кода, а не самостоятельная реализация функции. Fixture, mock и тестовый provider не считаются готовым продуктом.

**Последний подтверждённый прогон до текущих изменений TDM-4 (28.12.2026):** полный Backend suite — 156 passed, 1 предупреждение Starlette/httpx; целевые migration/Product Registry/Relationship/WMS tests — 45 passed; Ruff, mypy для WMS provider и compileall изменённых Backend-файлов прошли. Текущие изменения Product Registry/TDM после этого прогона не запускались и не проверялись тестами.

**Актуальная проверка TDM без подключения к базам (28.12.2026):** проверка синтаксиса 36 Python-файлов прошла без создания файлов байткода. Штатный `validate_release_product_migrations()` подтвердил manifests CRM/Tasks/Warehouse, контрольные суммы, версии ревизий, branch labels и продуктовые зависимости; отсутствующих родителей в исходных цепочках Core/Tenant не найдено. Это не запуск Pytest и не подтверждение фактической схемы БД. Выявлены блокеры разделения API/Worker и начального заполнения новой Tenant DB; TDM-2–4 остаются [~]. Подробности и границы проверки: [отчёт о проверке TDM](<_archive/2026-12-28/Проверка TDM-2–4 без изменения баз данных.md>).

**Исправления после аудита (28.12.2026):** в исходниках устранён конфликт API/Worker, добавлена явная регистрация каталога в отдельном Worker и порядок подготовки организации «Tenant baseline → схемы стартовых продуктов → начальные данные → активация в Core». Повтор provisioning учитывает предков уже записанных ревизий. Новый отдельный набор `tests_unit/test_tdm_registration.py` выполнил 14 проверок без PostgreSQL и миграционных фикстур; все прошли. Работа с реальными Core/Tenant DB, Vault и полная проверка API/Worker ещё не выполнялись; TDM-2–4 остаются [~]. Подробности: [отчёт об исправлениях TDM](<_archive/2026-12-28/Исправление блокеров API и регистрации TDM.md>).

**Подготовка изолированной приёмки (28.12.2026):** добавлены [сценарий испытаний](<../backend/deploy/tdm/ACCEPTANCE.md>) и проверка конфигурации `preflight.py` без сети, миграций и чтения файлов секретов. В isolated API template добавлен отсутствовавший default cluster. Общий отдельный набор выполнил 26 unit-проверок без БД; все прошли. Preflight реальной среды и сама приёмка не запускались. Следующая подготовительная задача — согласованный сценарий начального заполнения изолированного Core Registry и создания двух операторов; публичного CRUD кластеров и HTTP-выдачи entitlement пока нет. См. [отчёт о подготовке](<_archive/2026-12-28/Подготовка изолированной приёмки TDM.md>).

##  Источники истины

1. Корневой `AGENTS.md` — общие правила проекта.
2. `Архитектура ядра Crystal Platform.md` — утверждённые архитектурные границы и целевая модель.
3. Специализированные спецификации — утверждённые технические контракты конкретных подсистем.
4. Настоящий файл — единый актуальный план, статусы и очередность работ.
5. `Instructions.md` — требования к CRM как отдельному продукту.
6. `Work-Order.md` — процесс выполнения инженерных задач.
7. `Аудит текущей архитектуры Crystal Platform.md` — исторический baseline, не текущий план.
8. `_archive/` — история завершённых работ и прежних планов; не источник текущего статуса.

Если отчёт расходится с локальным кодом, статус определяется по исходникам, миграциям, фактической схеме и воспроизводимым проверкам.

##  План работ!

## 1. Архитектура и БД

- [x] Приложение построено как модульный монолит: единый Backend FastAPI и Frontend Vue.
- [x] Текущая tenant-изоляция логическая: единый SQLAlchemy Engine/Session factory из `CRYSTAL_DATABASE_URL`, tenant-aware запросы и ограничения.
- [~] Platform Core выделяется из tenant-модулей. Identity: глобальные ORM-модели Identity/Organizations/Memberships находятся в `app/platform_core/identity/models.py`; Identity Services, ошибки и DTO — в `identity/`, аудит отделён портом `IdentityAuditRecorder`, старый `identity_access.service` сохранён как compatibility facade с tenant AuditLog adapter. Политики ролей и разрешений находятся в `app/platform_core/authorization/permissions.py`, 18 внутренних точек импорта переведены на Core-путь. Product Registry: глобальные контракты, manifests, реестр, DTO и сервис каталога перенесены в `app/platform_core/product_registry/`; регистрация встроенных продуктов собрана в composition root `app/bootstrap/product_registry.py` и выполняется при импорте `app.main` до обработки запросов. Совместимые фасады оставлены в `app/modules/product_registry/`. Отдельных глобальных ORM-таблиц каталога пока нет: доверенный каталог code-backed. `TenantProductEntitlement`, `TenantProductInstallation`, `TenantProductConfiguration` и lifecycle-сервис остаются tenant-owned: они содержат состояние организации, ссылки на tenant/user и операции с tenant AuditLog/Outbox. ORM metadata разделены на `CoreBase` и `TenantBase`; ссылки tenant-моделей на Core `organizations/users/memberships` представлены UUID без межбазовых FK. Проверка таких ссылок должна выполняться через Core contracts и межбазовые lifecycle workflows. Для Core и Tenant подготовлены отдельные Alembic configs/env с fail-closed URL и transaction-scoped advisory locks. Созданы Core baseline `core_0001` и Tenant baseline `tenant_0001` (обе не применялись); Tenant baseline содержит общую инфраструктуру, а CRM/Tasks/Warehouse вынесены в отдельные product revisions. Core Outbox ещё не реализован; добавлены Core Audit ORM-модель, durable TDM operation ledger и отдельные Core/Tenant runtime sessions с API dependencies. Legacy chain сохранена отдельно и autogenerate отключён.
- [ ] Отдельная Platform Core DB и отдельная Tenant DB для каждой организации не реализованы.
- [x] Read-only проверка текущей Alembic revision основной БД показала `0034_warehouse_product_entities (head)`.
- [x] Миграция 0034 содержит постоянные таблицы `warehouses` и `warehouse_products`. По ранее подтверждённой истории её применил пользователь; в рамках настоящей актуализации миграции не запускались.
- [~] Tenant Database Manager реализуется по этапам TDM. TDM-0 зафиксировал ownership/defaults; TDM-1 разделил Core/Tenant ORM metadata и подготовил независимые Alembic environments. Registry models/service, SecretProvider contract и local/test adapter, resolver и bounded pool manager подключены к FastAPI lifespan и Tenant API dependencies. Основные API-модули уже маршрутизируют Core/Tenant reads и writes раздельно; Event Worker пока legacy и блокирует включение Core routing. Добавлены durable idempotent TDM operations, Core baseline revision и gated local/test provisioning worker с раздельными provisioning/migration/runtime credentials. Core/Tenant baseline и CRM/Tasks/Warehouse product revisions подготовлены, но не применялись. Product Registry install/upgrade теперь проверяет release-bound manifest и ставит TDM `migrate` operation; worker поддерживает `provision` и продуктовые миграции по отдельным Alembic branch labels. TDM-4 добавил Vault production adapter, lifecycle handlers validate/backup/restore/move/decommission и Core/Tenant workflows registration/Membership deactivation; эксплуатационные prerequisites и runtime verification перечислены в статусе TDM-4 ниже.
- [x] TDM-0 — implementation baseline v0.2: определены границы Core/Tenant ownership, технические defaults, лимиты подключений, требования к секретам, миграциям и cutover.
- [x] TDM-1 — Core/Tenant ORM metadata разделены (`CoreBase`/`TenantBase`), cross-database FK заменены UUID-контрактами, подготовлены отдельные Alembic configs/env с fail-closed URL. Core baseline `core_0001` и Tenant baseline `tenant_0001` подготовлены на TDM-4; обе цепочки ещё не применялись.
- [~] TDM-2 — добавлены Core Database Registry models (`DatabaseCluster`, `TenantDatabasePlacement`), read-only placement lookup, `SecretProvider` contract, local/test `EnvironmentSecretProvider`, безопасная сборка DB URL, `TenantDatabaseResolver`, bounded LRU/TTL Engine pool и отдельный Core Engine/session factory. Resolver подключён к FastAPI lifespan и используется Tenant session dependency. Unit tests добавлены, но не запускались; Core baseline `core_0001` и Tenant baseline `tenant_0001` созданы, но не применялись. На этапе TDM-2 production SecretProvider отсутствовал; production Vault adapter добавлен на TDM-4.
- [~] TDM-3 — добавлены отдельные Core/Tenant session dependencies и guards; Core отдельно проверяет User/Membership/permissions, затем Tenant session маршрутизируется через Registry. Auth/profile и основные CRM/Tasks/WMS/Relationships/Product Registry/Audit endpoints переведены на новые границы. Tenant-сервисы больше не JOIN-ят Core User и проверяют участников через отдельные Core Identity directory contracts. На этапе TDM-3 Registration и Membership deactivation были fail-closed; в TDM-4 добавлены durable cross-DB workflows через TDM operation ledger (без преждевременного перехода к Core Outbox TDM-5); Event Worker запрещён при включённом Core routing до TDM-5. Core Audit ORM и Core baseline revision `core_0001` добавлены; migration не применялась. Runtime/test проверки не запускались.
- [~] TDM-4 — созданы Core baseline `core_0001` и Tenant baseline `tenant_0001`; Tenant baseline содержит общую tenant-инфраструктуру и marker физической БД. Подготовлены отдельные product revisions: CRM `crm_0001`, Tasks `tasks_0001`, Warehouse `warehouse_0001`; зависимости зафиксированы. ProductMigrationManifest проверяет SHA-256, revision, branch label, source path, Alembic ancestry и зависимости релиза; Product Registry install/upgrade ставит durable Core `migrate` operation, а worker применяет конкретную product branch и финализирует Tenant Product Registry/audit/Outbox. Существующий `SecretProvider` сохранён и расширен методами store/delete; production adapter Vault KV v2 подключён через тот же контракт, EnvironmentSecretProvider оставлен для local/test. Worker обрабатывает provision/migrate/validate/backup/restore/move/decommission/deactivate_membership. Lifecycle service проверяет identity, роли и cross-tenant CONNECT; backup использует pg_dump, SHA-256, S3 SSE-KMS и Object Lock retention 30 дней; restore строит отдельную БД, вводит maintenance gate/drain и переключает placement только после проверки; move блокирует новые Tenant sessions до финального backup, дожидается активных транзакций и сохраняет source DB; decommission требует approval/retention/legal-hold flags и проверяет owner/identity. Runtime provision создаёт tenant-scoped PostgreSQL migration/runtime roles из Vault credentials. Core registration теперь создаёт inactive Organization + Membership + placement + durable provision operation; worker создаёт Tenant defaults и активирует Organization только после успешного seed. Membership deactivation выполняется как Core update + durable operation; Tenant worker создаёт idempotent notice и сохраняет старые назначения для ручной обработки. Добавлены настройки Vault, S3/KMS/Object Lock, default cluster и worker. Внешние prerequisites не настроены: Vault policies/identity, default cluster, provisioning credentials, S3 bucket/KMS/Object Lock/IAM и pg_dump/pg_restore binaries. Platform-admin API для validate/backup/restore/move/decommission, журнала операций, detail, retry/cancel добавлен в `api/v1/endpoints/tdm_admin.py`; доступ ограничен отдельным allowlist `CRYSTAL_TDM_PLATFORM_ADMIN_USER_IDS`, а decommission требует двух разных platform operators. Platform TDM UI добавлен в Frontend, доступ к пункту меню и маршруту определяется отдельной проверкой Platform Operator API. Отдельный реестр legal holds пока отсутствует; clearance фиксируется подтверждением двух операторов и проверяется по S3 legal-hold metadata. Отдельный worker entrypoint вынесен из FastAPI; deployment-профили API/worker/isolated подготовлены, но инфраструктура ещё не создана. Core/Tenant миграции не применялись, базы не подключались; после исправления блокеров прошли 14 изолированных unit-проверок без БД, интеграционные тесты/линтеры/type checks не запускались. TDM-4 остаётся [~].
- [x] Alembic-цепочка включает миграции 0024–0034: отношения, policies, lifecycle, archive/restore, history, retention, Outbox/Inbox, Product Registry, repair Event Delivery, legacy product bootstrap и WMS entities.

## 2. Product Registry — фактическое состояние

- [x] Глобальные Product Registry contracts, manifests, registry, response DTO и catalog service находятся в `backend/app/platform_core/product_registry/`.
- [x] Встроенные CRM, Tasks и Warehouse регистрируются composition root `backend/app/bootstrap/product_registry.py` при импорте `app.main`, до обработки запросов (не внутри lifespan); пакетная регистрация каталога атомарна.
- [x] Compatibility facades сохранены в `backend/app/modules/product_registry/` для старых внутренних импортов.
- [x] `TenantProductEntitlement`, `TenantProductInstallation`, `TenantProductConfiguration` и tenant lifecycle service остаются в `backend/app/modules/product_registry/`: это данные и операции конкретной организации, а не глобальные модели Core.
- [x] В manifests есть WMS и четыре relationship definitions; WMS имеет `default_entitlement=false`, `default_install=false`, `default_activate=false` и не подключается автоматически новым организациям.
- [~] `provision_default_products()` выдаёт стартовые entitlement. В legacy monolithic режиме сохраняет bootstrap CRM/Tasks install/configuration, поскольку их схемы уже находятся в legacy migration chain; при отдельной Core/Tenant архитектуре не помечает продукты установленными до применения product revisions через TDM.
- [x] Product Registry предоставляет глобальный каталог и tenant entitlement/install/configuration/lifecycle API; Backend защищает WMS через `require_product("warehouse")`.
- [~] Frontend-навигация не управляется динамически через manifest/доступность продуктов.
- [x] Тест `backend/tests/test_product_registry.py` синхронизирован с каталогом из CRM, Tasks и WMS; проверены manifest_current и поведение нового tenant: CRM/Tasks подключены, WMS не выдан и не установлен.
- [ ] Не подтверждена полная согласованность всех product registry сценариев, тестов, навигации и состояний WMS на всех организациях.

## 3. WMS — фактический состав

- [x] Постоянные ORM-модели `Warehouse` и `WarehouseProduct`.
- [x] Миграция 0034 с tenant-scoped уникальностью, индексами и archive-полями.
- [x] Backend CRUD складов и каталога товаров.
- [x] Archive/Restore/Delete для складов и товаров с общим lifecycle/Relationship Service.
- [x] WMS provider для двух Entity types подключён к штатному Product Registry.
- [x] Четыре generic relationship definitions: склад ↔ компания, склад ↔ сделка, склад ↔ контакт, товар ↔ сделка.
- [x] API WMS включён в общий v1 router и защищён product guard и permissions.
- [x] Frontend содержит список и форму складов/товаров, маршруты и пункт меню.
- [~] WMS пока является базовым каталогом складов и товаров, а не полноценной системой складского учёта.
- [ ] Нет документов и строк складских операций.
- [ ] Нет прихода, расхода, перемещения и инвентаризационной корректировки.
- [ ] Нет журнала движений (stock ledger), остатков и истории изменения остатков.
- [ ] Нет правил резервирования, доступного остатка и контроля отрицательных остатков.
- [ ] Нет транзакционного проведения складских документов, идемпотентности проведения и сторно.
- [~] Меж продуктовые связи через Relationship Service реализованы на базовом уровне; сквозной бизнес-сценарий 
  «CRM-сделка → складской документ → движение → остаток» отсутствует.
- [~] Пункт WMS в `SidebarLayout.vue` статический и отображается без проверки установки/активации WMS для текущей организации. Это противоречит manifest defaults.
- [ ] Не завершена пользовательская документация WMS и эксплуатационные сценарии.

## 4. Membership lifecycle

- [x] Деактивация Membership сохраняет прежние назначения в сделках и задачах; в Core/Tenant режиме Core Membership деактивируется вместе с durable operation, а Tenant notice/assignment snapshots создаются отдельным worker шагом.
- [x] Сервис фиксирует назначения владельца и дополнительных участников для Deal и Task.
- [x] Создаются идемпотентные Tenant notices и snapshots назначений для ручной обработки; при отсутствии назначений создаётся resolved notice как idempotency marker.
- [x] Есть API просмотра уведомлений и API переназначения/снятия назначения.
- [x] Есть Frontend-компонент уведомлений для owner/admin с выбором нового активного сотрудника или снятием назначения.
- [x] Физическое удаление членства защищено FK `ON DELETE RESTRICT` от связанной записи уведомления; отдельного API удаления Membership в текущем endpoint-файле нет.
- [~] Реализовано внутрисистемное уведомление в Workspace. Внешние каналы (email/push) и расширение на назначения будущих продуктов не подтверждены.
- [ ] После появления новых продуктов расширить сбор назначений и ручную обработку на их сущности, не очищая старые назначения автоматически.

## [x] 6. Защита и воспроизводимость Backend-проверок

Production-инфраструктура тестирования присутствует в `backend/tests/conftest.py`:

- [x] Проверка драйвера PostgreSQL, имени БД `crystal_crm_test` и локального host.
- [x] Проверка `CRYSTAL_ENVIRONMENT` до импорта приложения и выполнения фикстур.
- [x] Межпроцессная блокировка сессии Pytest для Alembic и cleanup.
- [x] Миграции тестовой схемы запускаются только после получения блокировки.
- [x] Очистка выполняется в `finally`, Engine и rate limits освобождаются при ошибке cleanup.
- [x] В cleanup перечислены текущие WMS-таблицы `warehouses` и `warehouse_products`.

Исторические проверки: полный Backend suite на соответствующих этапах доходил до 112 passed; Ruff, compileall и mypy проходили.

**Ограничение:** cleanup содержит явный перечень таблиц. При добавлении складских документов, строк, ledger и остатков его необходимо расширять и проверять порядок очистки. Внешние ручные Alembic-процессы не используют эту блокировку автоматически.

## [x] 6. Базовый Relationship Service

В локальном коде присутствуют:

- [x] Typed/generic relationship storage и общий сервис чтения.
- [x] Definitions и provider registry.
- [x] Tenant scope, default deny при отсутствии policy и проверки полномочий обеих сторон.
- [x] Фильтр relation_code и объединённая пагинация typed/generic.
- [x] Soft delete и повторное создание generic-связи.
- [x] Advisory locks для пар endpoints и cardinality slots.
- [x] Транзакционная проверка конечной кратности и защита от конкурентных дублей.
- [x] Аудит и rollback без частичной записи отношения.

Историческая проверка: relationship suite — 13 passed; полный Backend suite — 112 passed.

## [x] 7. Typed providers CRM и Tasks

- [x] Deal ↔ Company, Contact, Lead.
- [x] Task ↔ Company, Contact, Lead.
- [x] Company ↔ Contact через `ContactCompanyLink`.
- [x] Lead ↔ Company/Contact.
- [x] Task ↔ Deal через существующий `Task.deal_id`.
- [x] Providers используют публичные query-функции доменных сервисов.
- [x] Typed FK и link-table остаются источниками истины и не дублируются в generic storage.
- [x] Миграция 0025 и tenant policies для typed definitions.

Историческая проверка: relationship suite — 13 passed; полный Backend suite — 112 passed.

**Ограничение:** для FK-backed typed relationships точная история времени переназначения FK не хранится как отдельная история назначения; provider использует timestamp доменной записи. Это следует учитывать при требованиях к полной аудируемости изменения каждой связи.

## [x] 8. Lifecycle, Archive/Restore и история отношений для CRM/Tasks

- [x] Delete policies RESTRICT, PRESERVE_TOMBSTONE и DETACH.
- [x] Lifecycle events и allowlist snapshots без копирования лишних персональных данных.
- [x] Блокировки endpoint при удалении и создании generic relationship.
- [x] Archive/Restore для Company, Contact, Lead, Deal и Task.
- [x] Сохранение существующих typed/generic relationships при архивировании.
- [x] Запрет изменения архивных сущностей и создания новых отношений с архивным endpoint.
- [x] Tenant-scoped lifecycle history API и tombstone previews.
- [x] Безопасное восстановление generic relationship после восстановления обоих endpoint.
- [x] Retention policy и bounded purge с `FOR UPDATE SKIP LOCKED`.
- [x] Периодический purge подключён к worker.

Исторические проверки: полный Backend suite — 131 passed; relationship + retention — 24 passed; Ruff, mypy и Frontend type-check/lint проходили.

**Граница:** этот статус относится к пяти CRM/Tasks-сущностям. WMS использует общий механизм для своих двух типов, но его полный регрессионный и эксплуатационный сценарий ещё не завершён.

## [~] 9. Transactional Outbox/Inbox и worker

Реальная инфраструктура в `backend/app/modules/events/` и миграции присутствуют:

- [x] Версионированный EventEnvelope.
- [x] Transactional Outbox: событие записывается в бизнес-транзакции.
- [x] Event deliveries, attempts и Inbox.
- [x] Trusted consumer registry.
- [x] Dispatch/claim через `SKIP LOCKED`, leases, retry/backoff, dead-letter и replay.
- [x] Inbox-дедупликация и атомарность handler side effects + ACK.
- [x] Worker запускается через FastAPI lifespan при включённой настройке и корректно останавливается.
- [x] Worker периодически запускает relationship retention.
- [x] Публикация событий уже встроена в часть CRM, Tasks, lifecycle и Product Registry операций.
- [x] Repair migration 0032 восстанавливает недостающие объекты Event Delivery.

**Не завершено:**

- [ ] Зарегистрировать реальные production consumers для согласованных бизнес-сценариев.
- [ ] Определить обработчики уведомлений, интеграций и межпродуктовых процессов; не регистрировать фиктивные consumers.
- [ ] Добавить эксплуатационную наблюдаемость очереди: lag, retry, dead-letter, ошибки и ручной replay.
- [ ] Проверить поведение при реальной обработке событий, повторной доставке и восстановлении после частичного сбоя.

Фактическая проверка локального Backend: `register_consumer()` объявлен в registry, но вызовов регистрации из штатного `backend/app` нет. Историческая проверка инфраструктуры: полный Backend suite — 138 passed; events + migrations — 12 passed.

## [~] 10. Product Registry и доступность продуктов

- [x] ProductManifest с версиями, зависимостями, permissions, capabilities, events, navigation, configuration и relationship definitions.
- [x] Trusted runtime registration manifests/providers.
- [x] Tenant entitlement, installation и configuration.
- [x] Install/activate/disable, suspend/resume, grant/revoke.
- [x] Dependency/version validation и manifest digest.
- [x] Backend product guards и Product Registry API.
- [x] Сохранение данных при отключении продукта.
- [x] Автоматическое подключение CRM/Tasks новым организациям.
- [x] Legacy bootstrap CRM/Tasks миграцией 0033.
- [x] WMS manifest и providers зарегистрированы в локальном runtime, но WMS не включается организациям по умолчанию.
- [x] Привести `backend/tests/test_product_registry.py` в соответствие с текущим реестром из трёх встроенных продуктов и правилами default availability.
- [ ] Проверить bootstrap, install/activate/disable и entitlement lifecycle для WMS на актуальных тестах.
- [ ] Реализовать динамическое управление модулями, если оно входит в утверждённый объём первой версии.
- [ ] Реализовать UI управления доступностью продуктов и модулей.

Историческая проверка CRM/Tasks Product Registry: полный Backend suite — 146 passed. Она предшествует текущему подключению WMS и не подтверждает согласованность нового состава реестра.

## [x] 11. Динамический каталог межпродуктовых отношений в интерфейсе

- [x] RelationshipPanel получает definitions через API для Entity Reference.
- [x] Отображает typed и generic отношения раздельно.
- [x] Учитывает tenant policy и server-side capabilities.
- [x] Typed relations остаются read-only в универсальном каталоге.
- [x] Подключена к карточкам Company, Contact, Lead, Deal и Task.
- [x] Показывает lifecycle history, tombstones и допустимое восстановление.
- [x] Навигация использует локальный route_key allowlist.

Историческая проверка: 21 relationship tests passed; Frontend type-check/lint/build проходили. Полный Backend suite на этапе 7 не запускался.

**Ограничение:** наличие общей панели не означает готовность динамической навигации всего приложения. Sidebar сейчас содержит статические пункты CRM, Tasks и WMS; доступность продукта и его manifest navigation не управляют меню.

## [x] 12. Архитектурная проверка этапа — provider-контракт на тестовом WMS

Исторически проверены четыре generic definitions, entitlement, install/activate, default deny, capabilities, создание/чтение/удаление связей, archive/restore и tombstone lifecycle.

Это **только архитектурная проверка**, а не реализация WMS. Test-only provider был временной архитектурной проверкой; локальный поиск подтвердил отсутствие зависимых вызовов, файл удалён. Текущие проверки используют постоянные WMS-модели и штатный provider.

- [x] Исторический provider-контракт проверен тестами: 7 passed.
- [x] После этой проверки появился отдельный production WMS-контур, описанный в разделе 3.3.
- [x] Неиспользуемый test-only provider удалён после проверки отсутствия зависимых тестов; контрактные сценарии перенесены на штатные providers.

## 13. Следующие работы

### Стабилизация TDM — выполненные исправления и оставшиеся проверки

- [x] Подготовить изолированную приёмку без запуска миграций: сценарий, критерии, preflight конфигурации, исправление isolated API template и 12 дополнительных unit-проверок. Итоговый набор — 26 tests, OK; работающие сервисы не проверялись.
- [ ] Подготовить согласованный сценарий начального заполнения изолированного Core Registry и создания первых двух Platform Operators; для положительного испытания установки WMS — отдельный шаг выдачи entitlement через существующий сервис. Не применять подготовленный сценарий без разрешения.
- [x] Устранить конфликт настройки API/Worker в исходниках. `tdm_worker_enabled` управляет только запуском отдельного Worker; регистрация и постановка product migration из API требуют Core DB и не зависят от флага запуска Worker внутри API-процесса. Проверка полного API-сценария остаётся открытой.
- [x] Реализовать порядок подготовки новой организации: baseline, проверенные схемы стартовых продуктов в порядке зависимостей, затем tenant defaults и только после успеха — активация Core Organization. WMS не устанавливается по умолчанию. При повторе учтены применённые предки текущих heads; проверены порядок и остановка при ошибке, но не реальное выполнение PostgreSQL/Alembic.
- [x] Явно вызывать `register_builtin_products()` в отдельном Worker до обработки заданий, без зависимости от импорта `app.main`. Сквозной запуск Worker ещё не проверен.
- [~] Добавить проверки разделения API/Worker, provisioning/registration, product migrations, Vault adapter, retries и отказов, а также запрета подключения к чужой Tenant DB. Добавлены и успешно выполнены 14 изолированных проверок выбора стартовых схем, их зависимостей, предков ревизий и порядка orchestration. Проверки API, Vault, фактического применения схем, tenant isolation и компенсаций остаются открытыми.
- [x] Создать отдельный набор `backend/tests_unit/`, не наследующий `tests/conftest.py`. Проверки запускаются из `backend` командой `py -3.13 -B -m unittest discover -s tests_unit -p test_tdm_registration.py -v`; подключения к БД не требуются. Полный интеграционный набор по-прежнему применяет миграции и требует отдельного разрешения.

Эта задача проверяет и стабилизирует уже внесённые изменения TDM; исторический P0 не переоткрывается и его старые результаты не выдаются за проверку текущего кода. Следующий продуктовый этап по прежней очередности — P1.1; его проектирование не требует полного завершения TDM. Подключение новой Core/Tenant-маршрутизации совместно с Event Worker заблокировано до TDM-5.

### P0. Согласовать локальный код, тесты и продуктовые контракты

- [x] Исправить устаревшие ожидания `test_product_registry.py`: каталог содержит CRM, Tasks и WMS; новый tenant по умолчанию получает CRM/Tasks, но не WMS.
- [x] Проверить manifest digest для всех встроенных продуктов и согласованность миграционного bootstrap.
- [x] Перенести проверки WMS relationships на реальные ORM-модели/providers; удалить неиспользуемый `backend/tests/support/warehouse_provider.py`, если не останется самостоятельного необходимого сценария.
- [x] Проверить, что `test_warehouse_relationships.py` покрывает все четыре определения, обе стороны чтения, policy, permissions, archive/restore, delete/tombstone и tenant isolation.
- [x] Проверить `conftest.py` cleanup: текущие WMS-таблицы `warehouses` и `warehouse_products` включены; новых WMS-таблиц в P0 не добавлялось.
- [x] Проверить текущую Alembic revision и схему основной БД read-only способом перед DB-работами: `crystal_crm`, `0034_warehouse_product_entities (head)`.
- [x] Запустить целевые тесты Product Registry/WMS после синхронизации тестов с production-кодом: 45 passed.
- [x] Запустить полный последовательный Backend suite на `crystal_crm_test` после согласования тестовых контрактов: 156 passed, 0 failed.
- [x] Повторить Ruff, mypy и compileall для изменённых Backend-модулей.
- [x] Frontend type-check/lint не запускались: Frontend-код и компоненты в P0 не изменялись.
- [x] Не применять миграции автоматически и не менять `crystal_crm` без отдельного разрешения.

**Критерий готовности:** локальный код, manifests, tests, миграции и API-контракты согласованы; тесты проверяют production providers и модели, а не подменяют их фикстурами. Подтверждение: целевые наборы — 45 passed; полный Backend suite — 156 passed, 0 failed; Ruff/mypy/compileall — успешно.

### P1. Завершить WMS как реальный складской продукт

#### P1.1. Утвердить доменную модель

- [ ] Определить складские документы и их типы: приход, расход, перемещение, инвентаризационная корректировка.
- [ ] Определить жизненный цикл документа: черновик, проведение, отмена/сторно; правила редактирования после проведения.
- [ ] Определить точность количеств, единицы измерения и правила преобразования.
- [ ] Утвердить политику отрицательных остатков, резервов и доступного остатка.
- [ ] Определить неизменяемый stock ledger как источник истины и модель согласованного остатка.
- [ ] Определить транзакционные блокировки, конкурентное проведение и идемпотентность операций.
- [ ] Утвердить tenant-scoped ограничения и связи документов с Product Registry/Relationship Service.

#### P1.2. Реализовать Backend и хранение

- [ ] Создать модели складских документов и строк.
- [ ] Реализовать приход товара на склад.
- [ ] Реализовать расход товара со склада.
- [ ] Реализовать перемещение между складами парными движениями в одной транзакции.
- [ ] Реализовать инвентаризационную корректировку.
- [ ] Реализовать проведение, отмену/сторно и неизменяемую историю.
- [ ] Реализовать ledger движений и достоверные остатки по складу/товару.
- [ ] Реализовать резервирование и доступный остаток после утверждения правил.
- [ ] Защитить операции permissions, tenant isolation, audit и idempotency keys.
- [ ] Публиковать Outbox events в той же транзакции, что и складское движение.
- [ ] Создать Alembic migrations; применение к основной БД выполнять только после отдельного разрешения.

#### P1.3. Интегрировать WMS с CRM и интерфейсом

- [ ] Связать складские документы с CRM-сценариями через Entity Reference и Relationship Service, без межпродуктовых FK.
- [ ] Реализовать сценарий от сделки/компании до складского документа.
- [ ] Создать интерфейсы приходов, расходов, перемещений и корректировок.
- [ ] Создать карточку документа со строками, проведением и историей.
- [ ] Создать экран остатков и карточку движения товара.
- [ ] Реализовать поиск, фильтры, пагинацию, валидацию и обработку ошибок.
- [ ] Скрывать WMS-навигацию, если продукт не установлен/не активирован или нет полномочий.
- [ ] Проверить полный пользовательский сценарий: создать склад и товар → провести операцию → увидеть движение → увидеть корректный остаток.

#### P1.4. Критерии готовности WMS

- [ ] Нет операций, которые изменяют остаток без записи в ledger.
- [ ] Повторное проведение не создаёт дублирующих движений.
- [ ] Конкурентные операции не приводят к потерянным обновлениям и некорректным остаткам.
- [ ] Архивирование/удаление учитывает документы и историю.
- [ ] Права и tenant isolation проверяются на Backend.
- [ ] API, интерфейс, документация и эксплуатационные сценарии завершены.

### P2. Довести Product Registry и навигацию до платформенного уровня

- [ ] Сформировать Frontend navigation из manifest и фактической доступности продуктов организации.
- [ ] Скрывать неустановленные, отключённые и недоступные продукты.
- [ ] Проверять доступ к маршрутам и API независимо от видимости пункта меню.
- [ ] Реализовать UI каталога продуктов и управление entitlement/install/activation в пределах полномочий.
- [ ] Реализовать управление модулями продукта, если оно входит в утверждённый контракт.
- [ ] Обеспечить согласованность navigation items manifest, route_key allowlist и фактических Vue routes.
- [ ] Обеспечить корректный lifecycle продукта при отзыве entitlement, suspension и повторной активации.

### P3. Подключить production consumers Outbox/Inbox

- [ ] Составить список реальных бизнес-сценариев для consumers.
- [ ] Реализовать и зарегистрировать необходимые trusted consumers в runtime.
- [ ] Версионировать payload schemas и определить правила совместимости.
- [ ] Подключить согласованные сценарии уведомлений и межпродуктовых процессов.
- [ ] Реализовать мониторинг задержек, retry, dead-letter и ручной replay.
- [ ] Проверить идемпотентность и атомарность побочных эффектов на реальных обработчиках.
- [ ] Не создавать фиктивные consumers только ради отметки о завершении.

### P4. Platform Core и Tenant Database Manager

**Фактическое состояние:** по умолчанию приложение использует общую PostgreSQL базу с логической изоляцией организаций. В исходниках уже есть отдельные Core/Tenant sessions, Database Registry, ограниченный кэш Engine/pool, журнал устойчивых операций, provisioning/product migrations и lifecycle handlers. Vault SecretProvider реализован и выбран для production в runtime composition, но наличие работающего Vault и корректных политик не проверялось. Отдельный Worker, административный API и интерфейс добавлены; их сквозная работоспособность не подтверждена. Новые Core/Tenant базы и миграции в рамках проверки не подключались и не применялись. Результаты исправления найденных блокеров и оставшиеся проверки приведены в начале раздела 13; подробные отчёты связаны с результатами проверок в начале документа.

- [x] Граница Platform Core DB/Tenant DB и владельцы данных определены архитектурой и TDM baseline v0.2; это не подтверждает физический перенос данных.
- [x] Спецификация TDM и исходные параметры размещения, пулов, provisioning и восстановления зафиксированы; эксплуатационные показатели требуют отдельных проверок.
- [~] Реестр размещения и маршрутизация реализованы в исходниках; проверка физической идентичности БД и изоляции на реальном контуре не выполнена.
- [~] Ограниченный LRU/TTL-кэш async Engine/pool реализован; освобождение ресурсов, конкурентное использование, смена placement/credentials и нагрузочные ограничения требуют проверок.
- [x] Core/Tenant ORM metadata разделены на `CoreBase` и `TenantBase`; исходники найдены, соответствие фактическим схемам БД не проверялось.
- [x] Подготовлены отдельные Alembic migration domains, configs и env; Core/Tenant baseline и продуктовые ревизии существуют. Применение к БД не подтверждено этой проверкой.
- [~] Provisioning и проверка версии схемы реализованы; конфликт API/Worker и порядок registration seed исправлены в исходниках. Проверка на изолированном контуре не выполнена.
- [~] Vault adapter реализован и подключён к runtime composition; рабочее подключение, политики и восстановление после ошибок не проверены.
- [~] Backup/restore handlers и S3/KMS/Object Lock adapter существуют; резервное копирование и контрольное восстановление на реальном контуре не проверены.
- [~] Tenant move handler существует; согласованность данных, переключение и восстановление после сбоя требуют воспроизводимой проверки.
- [~] Контролируемый переход из общей БД описан в спецификации; перенос и сверка данных на изолированном контуре не проводились.
- [~] Аудит, leases, heartbeat, retry/backoff и отдельные компенсации реализованы; метрики и полное восстановление после частичных сбоев не подтверждены.
- [~] Platform Operator API/UI и отдельный Worker добавлены; проверки полномочий, согласований, повторов и отмен на работающем контуре не выполнены. Постоянного реестра legal holds пока нет.
- [ ] Проверить невозможность подключения к чужой физической Tenant DB; существующая проверка несовпадения tenant ID в pool manager не заменяет этот сценарий.
- [ ] TDM-5: разделить Core/Tenant Outbox и маршрутизацию фоновых обработчиков; сейчас FastAPI блокирует сочетание Core routing с legacy Event Worker.

Миграции, восстановление, перенос и удаление баз не выполнять без отдельного разрешения. Успешная проверка исходников и manifests не закрывает критерии эксплуатационной готовности TDM-2–4.

### P5. Развивать CRM по утверждённой продуктовой стратегии

Следующие направления указаны в `Instructions.md` как целевые свойства Crystal CRM. Они не считаются реализованными только потому, что описаны в требованиях.

- [ ] Адаптивный интерфейс: персональные рабочие пространства, панели, сохранённые фильтры, настраиваемые таблицы и карточки.
- [ ] Конструктор автоматизации: визуальные процессы, версии, журнал запусков, трассировка и обработка ошибок.
- [ ] Гибкая аналитика: отчёты, показатели, фильтры, экспорт и контроль прав.
- [ ] Открытая платформа разработчика: документированный API, webhooks, SDK, интеграционные ключи, scopes, лимиты и аудит.
- [ ] Единый интеллектуальный поиск по сущностям, отношениям, документам и истории.
- [ ] Полноценные мобильные сценарии, а не только уменьшенная desktop-версия.
- [ ] ИИ-функции в рамках полномочий пользователя с подтверждением критичных действий.
- [ ] Полный экспорт/импорт данных и файлов с сохранением связей и метаданных.
- [ ] Завершить базовые CRM-сценарии SMB и сквозные процессы продаж.
- [ ] Проверить UX, доступность, производительность, безопасность и целостность данных.

### P6. Следующие самостоятельные продукты

- [ ] Утвердить границы и требования MES.
- [ ] Спроектировать MES как отдельный продукт с собственными данными и публичными контрактами.
- [ ] Реализовать MES после готовности необходимых платформенных механизмов.
- [ ] Утвердить границы и требования ERP.
- [ ] Спроектировать ERP как самостоятельный продукт, не смешивая его доменную модель с CRM/WMS.
- [ ] Реализовать ERP по отдельному согласованному плану.

### P7. Сквозная готовность платформы и эксплуатации

- [ ] Документировать API и публичные контракты всех продуктов.
- [ ] Согласовать аудит и retention для бизнес-операций и межпродуктовых процессов.
- [ ] Проверить tenant isolation, RBAC/ABAC, product entitlement и доступ к архивным данным.
- [ ] Подготовить эксплуатационные процедуры резервного копирования и восстановления.
- [ ] Определить мониторинг Backend, worker, БД и очереди событий.
- [ ] Проверить производительность основных списков, связей, истории и складских остатков.
- [ ] Проверить экспорт/импорт и перенос данных без потери отношений.
- [ ] Синхронизировать README, HTML-документацию и технические спецификации с фактическим состоянием.

## 14. Правила закрытия задач

Пункт можно отметить [x] только если выполнены применимые критерии:

1. Production-код существует в штатном модуле и подключён к runtime.
2. API и пользовательский интерфейс реализуют полный заявленный сценарий.
3. Модели и миграции согласованы; фактическая revision БД проверена.
4. Tenant isolation, permissions, транзакции и lifecycle проверены.
5. Тесты относятся к текущему production-коду и не подменяют его mock/fixture/provider.
6. Результат проверен на актуальном коде; исторические отчёты не выдаются за свежий прогон.
7. Документация описывает реальное поведение и известные ограничения.
8. Не осталось блокирующих противоречий между кодом, тестами, manifest и миграциями.

Если инфраструктура реализована, а бизнес-сценарий отсутствует, фиксировать это как частичную готовность с отдельным пунктом на реализацию сценария.

## 15. Ведение единого плана

- Этот файл — единственный актуальный план работ в корне `Instructions/`.
- Отчёты о завершённых работах хранить в `Instructions/_archive/YYYY-MM-DD/`.
- Старые планы не вести параллельно и не возвращать в корень.
- Специализированные спецификации сохранять отдельно, если они описывают технический контракт, а не очередность работ.
- При изменении статуса обновлять этот файл и добавлять отчёт в архив.
- В каждом отчёте отделять production-реализацию, тестовые результаты и оставшиеся ограничения.
- Не применять миграции, не менять основную БД и не вмешиваться в пользовательские процессы без отдельного разрешения.
