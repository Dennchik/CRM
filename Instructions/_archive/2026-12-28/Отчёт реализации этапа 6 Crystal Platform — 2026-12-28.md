# Отчёт реализации этапа 6 Crystal Platform — 2026-12-28

## 1. Итог

Этап 6 «Product Registry, manifest и управление доступностью продуктов» реализован для текущих встроенных продуктов CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) и Tasks.

Реестр разделяет декларативное описание продукта, доверенную runtime-регистрацию исполняемых providers и состояние подключения продукта для конкретной организации. Продуктовая доступность проверяется на Backend; отключение продукта не удаляет его бизнес-данные и отношения.

## 2. Реализованный контракт

### ProductManifest

Реализован неизменяемый декларативный контракт продукта, включающий:

- product code, имя, описание, тип и semver-версию;
- версию Platform API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и диапазон совместимости;
- обязательные и необязательные зависимости с минимальными версиями;
- product permissions и capabilities;
- module manifests с версиями, permissions и capabilities;
- публикуемые и потребляемые event types;
- декларативную схему конфигурации с типами, ограничениями, defaults и признаком sensitive;
- navigation items;
- перечень принадлежащих продукту типов данных;
- relationship definitions и lifecycle policies;
- defaults для entitlement, установки и активации.

Manifest CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) и Tasks поставляются в коде приложения. Реестр проверяет уникальность кодов, semver и Platform API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) compatibility, зависимости и циклы, корректность module/relation codes, владельцев отношений и наличие runtime providers для обеих сторон отношений.

### Декларация и исполняемый код

Manifest — декларативные доверенные данные. Runtime providers регистрируются отдельно из поставляемого кода продукта. Внешний manifest не может загрузить произвольный исполняемый код в процесс Backend.

### Состояние продукта для организации

Состояния разделены на три независимых уровня:

1. **Entitlement** — действующее право организации пользоваться продуктом, включая granted/revoked и временные границы действия.
2. **Installation** — установлен ли продукт и каково его состояние: installing, installed, active, suspended, disabling или disabled.
3. **Configuration** — tenant-specific конфигурация продукта, валидируемая по декларативной схеме manifest.

Для установки сохраняются версия manifest и SHA-256 digest. Несовпадение установленного manifest с текущим контрактом блокирует активацию и защищённые операции.

### Product lifecycle и зависимости

Реализованы catalog, установка, активация, отключение, внутренние suspend/resume и выдача/отзыв entitlement.

- Установка и активация проверяют обязательные product dependencies, их активность, совместимость manifest и минимальную версию.
- Нельзя отключить продукт, пока установлен зависимый от него продукт.
- Отзыв entitlement блокирует продукт и каскадно приостанавливает зависимые установки.
- Возврат entitlement позволяет восстановить состояния через контролируемые resume/activate операции.
- Секретные значения не принимаются в обычную JSON (JavaScript Object Notation — формат обмена структурированными данными)-конфигурацию: отдельный secret store ещё не реализован.
- Отключение не удаляет бизнес-данные, историю и отношения.

### Backend enforcement

Проверка активного продукта подключена к CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) через `require_product`. Relationship service проверяет доступность обеих сторон отношения. Состояние продукта и entitlement нельзя обойти, просто вызвав endpoint напрямую.

### Регистрация организаций и миграция

Новые организации получают базовые CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) и Tasks при регистрации.

Миграция `0031_product_registry` создаёт:

- `tenant_product_entitlements`;
- `tenant_product_installations`;
- `tenant_product_configurations`.

Та же миграция backfill-ит CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks для уже существующих организаций, фиксируя текущие версии manifest и digest. Backfill меняет только платформенные записи доступности; бизнес-данные CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks не переносит и не удаляет.

Downgrade защищён guard-проверкой: миграцию нельзя откатить, если в Product Registry уже есть данные, которые будут потеряны.

## 3. API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)

- `GET /api/v1/catalog/products` — каталог доверенных продуктов и их декларативных контрактов.
- `GET /api/v1/organizations/current/products` — доступность продуктов текущей организации.
- `POST /api/v1/organizations/current/products/{product_code}/install` — установка.
- `POST /api/v1/organizations/current/products/{product_code}/activate` — активация.
- `POST /api/v1/organizations/current/products/{product_code}/disable` — отключение без удаления данных.
- `PUT /api/v1/organizations/current/products/{product_code}/configuration` — обновление валидируемой конфигурации.

Проверки выполняются в tenant context и с соответствующими platform/product permissions.

## 4. Интеграция с отношениями и событиями

Definitions существующих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks-отношений перенесены в ProductManifest. Runtime providers остаются отдельными доверенными реализациями, зарегистрированными кодом приложения. Relationship service продолжает получать providers через общий registry и не обращается напрямую к внутренним таблицам другого продукта.

Product lifecycle использует общий Transactional Outbox/Inbox helper для публикации событий в транзакции. Реальные production consumers в рамках этого этапа не подключались: для них нужны конкретные бизнес-сценарии последующих продуктов.

## 5. Тестирование и проверки

**Результат:** все перечисленные проверки пройдены.

- Полный последовательный Backend Pytest: **146 passed, 1 warning in 245.57s**.
- Ruff check: успешно — **All checks passed**.
- Ruff format --check: успешно — **162 files already formatted**.
- mypy: успешно — **105 source files**, ошибок нет.
- compileall для `app` и `migrations`: успешно.
- Alembic heads: единственная голова — `0031_product_registry (head)`.
- `git diff --check`: успешно.
- Дополнительная проверка digest manifests подтвердила совпадение CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks digest с константами backfill миграции.
- Миграции и полный тестовый прогон выполнялись только на `crystal_crm_test`. Основная `crystal_crm` не мигрировалась, не очищалась и не изменялась.
- Единственное предупреждение: StarletteDeprecationWarning об использовании `httpx` с `starlette.testclient`; к Product Registry оно не относится.
- Frontend type-check/lint/build не запускались: frontend-код этапа 6 не менялся.

## 6. Архитектурные границы v1

- В каталоге зарегистрированы только встроенные продукты CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) и Tasks.
- Billing/subscription provider и внешнее управление entitlement не входят в этап.
- Modules описываются в manifest, но отдельное включение/отключение модулей пока не предоставляется.
- Динамическое построение меню и Workspace по manifests — последующий UI-этап (User Interface — пользовательский интерфейс).
- Tenant Database Manager и физическое разделение Platform Core DB (Database — база данных) + Tenant DB (Database — база данных) не реализованы: все текущие таблицы остаются в единой PostgreSQL-базе с логической tenant-изоляцией.
- Внешний исполняемый код не загружается и не исполняется.

## 7. Graphify и Git

Graphify использован как основной инструмент архитектурного анализа и после обновления индекса совпал с локальным HEAD `c2c908164a7fb717c3c68ad5ea019626c0e40e9e`. Граф подтвердил вызовы `require_product()` из CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) endpoints, связь Relationship Service с provider registry и наличие migration backfill test. Графовые call edges имеют ограничение статического разрешения, поэтому их использовали вместе с чтением исходников и тестами.

Локальный Git HEAD при проверке: `c2c908164a7fb717c3c68ad5ea019626c0e40e9e`, commit message: «Product Registry и управление доступностью продуктов». Этот commit уже существовал на момент проверки; новый commit в рамках задачи не создавался. Рабочее дерево было чистым до добавления настоящего отчёта и актуализации статусной документации; отчёт и статусные изменения оставлены незакоммиченными.

## 8. Файлы реализации

**Новый Product Registry:**

- `backend/app/modules/product_registry/builtins.py`
- `backend/app/modules/product_registry/contracts.py`
- `backend/app/modules/product_registry/manifests.py`
- `backend/app/modules/product_registry/models.py`
- `backend/app/modules/product_registry/registry.py`
- `backend/app/modules/product_registry/schemas.py`
- `backend/app/modules/product_registry/service.py`
- `backend/app/api/v1/endpoints/product_registry.py`
- `backend/migrations/versions/0031_product_registry.py`
- `backend/tests/test_product_registry.py`

**Интеграция и совместимость:**

- `backend/app/api/v1/deps.py`
- `backend/app/api/v1/endpoints/activities.py`
- `backend/app/api/v1/endpoints/companies.py`
- `backend/app/api/v1/endpoints/contacts.py`
- `backend/app/api/v1/endpoints/deals.py`
- `backend/app/api/v1/endpoints/leads.py`
- `backend/app/api/v1/endpoints/pipelines.py`
- `backend/app/api/v1/endpoints/task_templates.py`
- `backend/app/api/v1/endpoints/tasks.py`
- `backend/app/api/v1/router.py`
- `backend/app/application/identity_access/register_organization.py`
- `backend/app/modules/identity_access/permissions.py`
- `backend/app/modules/relationships/definitions.py`
- `backend/app/modules/relationships/history.py`
- `backend/app/modules/relationships/providers.py`
- `backend/app/modules/relationships/service.py`
- `backend/migrations/env.py`
- `backend/tests/test_migrations.py`

**Документация:**

- `README.md`
- `backend/README.md`
- `documentation/architecture.html`
- `documentation/database-architecture.html`
- `Instructions/Актуальные документы и план работ Crystal Platform.md`

## 9. Итоговый статус

Этап 6 завершён. Product Registry v1 является единственным источником декларативных product manifests и relationship definitions для текущих встроенных продуктов. Доступность продуктов управляется на уровне организации и проверяется Backend; бизнес-данные сохраняются при отключении.

Следующий этап по утверждённому плану — динамический каталог отношений в интерфейсе, с использованием ProductManifest, providers, tenant policy и прав пользователя. Отдельно после этого предусмотрена проверка контракта на третьем продукте (WMS (Warehouse Management System — система управления складом)).
