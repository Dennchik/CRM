# Backend Crystal Platform

Backend — серверная часть Crystal Platform. Сейчас приложение построено как модульный монолит на FastAPI. CRM и задачи реализованы отдельными функциональными модулями внутри общего приложения; целевая архитектура предусматривает самостоятельные бизнес-продукты с публичными контрактами.

## 1. Требования

- Python 3.12 или 3.13.
- PostgreSQL для локальной базы разработки.
- Отдельная PostgreSQL-база для автоматизированных тестов.

Основные зависимости и допустимые диапазоны версий определены в `pyproject.toml`. Фиксированные номера версий здесь намеренно не дублируются.

## 2. Установка

В PowerShell из каталога `backend`:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

При наличии Python 3.12 можно использовать `py -3.12`.

Укажите в `.env` корректный `CRYSTAL_DATABASE_URL` и секрет приложения. Не помещайте секреты в документацию, исходный код или репозиторий. Для production используйте отдельную конфигурацию и защищённое соединение.

## 3. Запуск

Из каталога `backend`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

При запуске всего проекта используйте корневую команду `npm run dev` из README в корне репозитория.

Проверки доступности:

- `GET /api/v1/health/live` — процесс приложения отвечает.
- `GET /api/v1/health/ready` — приложение и основная база данных готовы принимать запросы.
- `/docs` — интерактивная документация HTTP API в локальном окружении, если она включена конфигурацией приложения.

## 4. Текущие модули

Фактические каталоги находятся в `app/modules/`:

| Модуль | Ответственность |
|---|---|
| `identity_access` | Пользователи, аутентификация, организации, членство и текущая авторизация |
| `companies` | Компании CRM |
| `contacts` | Контакты и специализированные связи контактов с компаниями |
| `leads` | Лиды CRM |
| `deals` | Сделки и воронки продаж |
| `tasks` | Задачи и проекты |
| `activities` | История взаимодействий |
| `audit` | Журнал аудита |
| `relationships` | Общий механизм typed/generic отношений, lifecycle, retention и адаптеры Product Registry |
| `product_registry` | Доверенные manifest, product/module contracts, entitlement, установка, активация и tenant availability |
| `events` | Transactional Outbox/Inbox, consumer registry, доставка событий и фоновый worker |

Это перечень существующих модулей Backend, а не утверждение, что все подсистемы целевой Crystal Platform уже созданы. Product Registry реализован для текущих встроенных продуктов CRM и Tasks; полное выделение Platform Core, Tenant Database Manager и динамический UI-каталог развиваются по отдельным этапам.

## 5. Архитектурные границы

- Platform Core отвечает за общую идентичность, организации, членство и платформенную авторизацию.
- Бизнес-продукт владеет своими моделями, данными и бизнес-правилами.
- Один продукт не должен изменять таблицы другого продукта или обходить его сервисы.
- Межпродуктовое взаимодействие выполняется через публичные application-контракты, providers, типизированные ссылки и события.
- Наличие связи между объектами не даёт пользователю право читать или изменять эти объекты: доступ проверяется отдельно на обеих сторонах.
- Неиспользуемый или отключённый продукт не должен автоматически терять данные и историю.
- Микросервисы не являются обязательной целью; исходная архитектура — модульный монолит.

## 6. Текущая и целевая модель баз данных

**Текущая реализация:** Backend использует единый `CRYSTAL_DATABASE_URL`, общий асинхронный Engine и фабрику сессий. Организации изолируются логически через подтверждённый tenant context и `tenant_id`.

**Целевая архитектура:** отдельная Platform Core DB для глобальных данных и отдельная Tenant DB для бизнес-данных каждой организации. Размещение баз на нескольких PostgreSQL-кластерах, маршрутизация, пулы, provisioning, миграции и перенос tenant должны управляться отдельной платформенной подсистемой Tenant Database Manager.

Целевая модель не реализована в текущем Backend. Не создавайте отдельную базу каждому сотруднику: единица изоляции — организация.

## 7. Межпродуктовые отношения

Backend-срез универсальных межпродуктовых отношений подключён к существующим CRM/Tasks-сущностям:

- typed-представление `tasks.task_deal_context` использует существующий `Task.deal_id`;
- typed providers читают Deal↔Company/Contact/Lead, Task↔Company/Contact/Lead, Company↔Contact через `ContactCompanyLink`, а также Lead↔Company/Contact;
- providers используют публичные query-функции продуктовых сервисов; relationship service не JOIN-ит внутренние таблицы чужих продуктов;
- typed FK и `ContactCompanyLink` остаются источниками истины и не дублируются в `product_relationships`;
- дополнительное generic-отношение `tasks.task_related_to_deal` хранится отдельно в `product_relationships`;
- API отношений и интерфейсная панель подключены к карточкам Deal и Task;
- tenant policies, разрешения организации и права пользователя проверяются отдельно.

Alembic head исходного кода — `0033_legacy_product_bootstrap`. Миграция 0031 создаёт entitlement, installation и configuration tables; `0033` идемпотентно восстанавливает стартовые права и активные установки CRM/Tasks для существующих организаций, у которых записи Product Registry отсутствовали. Миграция `0032_event_schema_repair` восстанавливает отсутствующие `event_deliveries.replay_count` и `event_delivery_attempts`. Миграции `0032` и `0033` применены к основной `crystal_crm` по запросу на исправление; бизнес-данные не удалялись. Автоматические тесты выполняются только в `crystal_crm_test`.

Product Registry использует доверенные code-based manifests; произвольный код и manifest из внешних источников не исполняются. Manifest фиксирует product/module contracts, версии, платформенную совместимость, зависимости, permissions, capabilities, события, navigation, configuration schema и relationship definitions. Runtime providers регистрируются отдельно из trusted application code. `tenant_product_installations` хранит manifest version и SHA-256 digest; несовместимый manifest блокирует активацию и доступ к API.

Entitlement (право использования), installation и activation — отдельные состояния. Отключение продукта сохраняет данные и отношения; обязательные зависимости не позволяют отключить продукт, пока зависимые продукты установлены. CRM/Tasks API защищены `require_product`; relationship service проверяет активность обеих сторон. Tenant configuration валидируется по manifest schema; секретные поля запрещены до появления отдельного secret store. Product Registry API: `/api/v1/catalog/products`, `/api/v1/organizations/current/products` и lifecycle/configuration команды.

Также реализованы delete lifecycle policies/tombstones, Archive/Restore, публичный typed/generic lifecycle history API, безопасное восстановление generic-связей и bounded retention/purge. Retention выполняется worker-ом по расписанию. Transactional Outbox/Inbox записывает событие в той же транзакции, что и бизнес-изменение; DB-backed worker распределяет доставки через SKIP LOCKED, поддерживает leases, retry/backoff, dead-letter и replay. Inbox UNIQUE `(consumer_code, event_id)` делает обработку идемпотентной. Production consumers пока не подключены; динамический UI-каталог и независимое управление модулями остаются следующими направлениями.

Настройки worker: `CRYSTAL_EVENT_WORKER_ENABLED`, `CRYSTAL_EVENT_WORKER_POLL_INTERVAL_SECONDS`, `CRYSTAL_EVENT_WORKER_BATCH_SIZE`, `CRYSTAL_EVENT_WORKER_MAX_ATTEMPTS`, `CRYSTAL_EVENT_WORKER_LEASE_SECONDS`, `CRYSTAL_EVENT_WORKER_RETRY_BASE_SECONDS`, `CRYSTAL_EVENT_WORKER_RETRY_MAX_SECONDS`, `CRYSTAL_EVENT_WORKER_SHUTDOWN_TIMEOUT_SECONDS`. Retention scheduler: `CRYSTAL_RELATIONSHIP_RETENTION_INTERVAL_SECONDS`.

Подробные технические решения и следующие этапы находятся в:

- `../Instructions/Спецификация универсальных межпродуктовых связей Crystal Platform.md`;
- `../Instructions/План реализации межпродуктовых связей Crystal Platform.md`;
- `../Instructions/Актуальные документы и план работ Crystal Platform.md`;
- `../Instructions/Отчёт реализации этапа 5 Crystal Platform — 2026-12-28.md`;
- `../Instructions/Отчёт реализации этапа 6 Crystal Platform — 2026-12-28.md`;
- `../Instructions/Отчёт исправления загрузки данных и Event Worker — 2026-12-28.md`.

## 8. Миграции и тесты

Миграции схемы выполняются только через Alembic.

```powershell
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check app tests migrations
.\.venv\Scripts\ruff.exe format --check app tests migrations
.\.venv\Scripts\mypy.exe app
```

Перед `alembic upgrade head` обязательно проверьте `CRYSTAL_DATABASE_URL`: команда применяет миграции к базе, указанной в текущем окружении. Не запускайте её для рабочей базы без отдельного разрешения.

Тесты должны использовать отдельную базу `crystal_crm_test` либо явно заданную `CRYSTAL_TEST_DATABASE_URL`. Перед тестовым запуском подтвердите адрес тестовой базы. Не очищайте и не пересоздавайте её автоматически при обнаружении ошибок окружения.

На 28.12.2026 полный последовательный backend Pytest после этапа 5 (Outbox/Inbox) завершился результатом **138 passed, 1 warning in 238.76s**. После этапа 6 полный backend Pytest: **146 passed, 1 warning in 245.57s**. После исправления схемы Event Delivery и backfill Product Registry полный backend Pytest: **147 passed, 1 warning in 239.98s**; дополнительный тест восстановления неполной схемы — **1 passed**. Ruff check и Ruff format --check: успешно; mypy: успешно, 105 source files. Alembic head — `0033_legacy_product_bootstrap`. Единственное предупреждение — StarletteDeprecationWarning об использовании httpx с starlette.testclient. Retention: `CRYSTAL_RELATIONSHIP_HISTORY_RETENTION_DAYS` (2555 дней) и `CRYSTAL_RELATIONSHIP_RETENTION_BATCH_SIZE` (500). Worker запускается из FastAPI lifespan.

## 9. Дополнительные правила

- Не выводите секреты и содержимое `.env` в отчёты.
- Не выполняйте ручные DDL/DML вместо миграций.
- Не применяйте миграции и не меняйте постоянные базы без разрешения.
- Проверяйте tenant context и права на каждом endpoint.
- При изменении API обновляйте соответствующие схемы, тесты и пользовательскую/техническую документацию.
- Для анализа архитектуры и зависимостей используйте Graphify; проверяйте актуальность его индекса относительно локального рабочего дерева.
