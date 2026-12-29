# Backend Crystal Platform

Backend — серверная часть Crystal Platform. Сейчас приложение построено как модульный монолит на FastAPI. CRM, задачи и базовый WMS реализованы отдельными функциональными модулями внутри общего приложения; целевая архитектура предусматривает самостоятельные бизнес-продукты с публичными контрактами.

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

Для Core/Tenant режима укажите в `.env` корректный `CRYSTAL_CORE_DATABASE_URL`, default cluster и секрет приложения. Не помещайте секреты в документацию, исходный код или репозиторий. Для production используйте отдельную конфигурацию и защищённое соединение.

## 3. Запуск

Из каталога `backend`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload --reload-dir app
```

При запуске всего проекта используйте корневую команду `npm run dev` из README в корне репозитория.

Общий запуск выполняет `deploy/dev.py`: в Windows API, Worker и интерфейс изолированы по консолям, чтобы reload API не завершал соседние сервисы. При остановке запуска или выходе одного сервиса завершаются остальные деревья процессов.

Общий запуск сам отслеживает Python-файлы `app/` без `__pycache__` и перезапускает только API, предварительно завершая прежнее дерево процесса. Встроенный reloader Uvicorn в общем запуске не используется: его Windows-сигналы могут оставлять старый процесс. При перезапуске текущий HTTP-запрос может оборваться; незавершённая транзакция БД откатывается, отдельный TDM Worker продолжает работу. Занятый порт 8001 блокирует повторный запуск.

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
| `warehouse` | Базовый WMS: склады, каталог товаров и межпродуктовые связи |

Это перечень существующих модулей Backend, а не утверждение, что все подсистемы целевой Crystal Platform уже созданы. Product Registry штатно регистрирует CRM, Tasks и WMS. WMS не подключается организациям по умолчанию. Полное выделение Platform Core, Tenant Database Manager и динамический UI-каталог развиваются по отдельным этапам.

## 5. Архитектурные границы

- Platform Core отвечает за общую идентичность, организации, членство и платформенную авторизацию.
- Бизнес-продукт владеет своими моделями, данными и бизнес-правилами.
- Один продукт не должен изменять таблицы другого продукта или обходить его сервисы.
- Межпродуктовое взаимодействие выполняется через публичные application-контракты, providers, типизированные ссылки и события.
- Наличие связи между объектами не даёт пользователю право читать или изменять эти объекты: доступ проверяется отдельно на обеих сторонах.
- Неиспользуемый или отключённый продукт не должен автоматически терять данные и историю.
- Микросервисы не являются обязательной целью; исходная архитектура — модульный монолит.

## 6. Текущая и целевая модель баз данных

**Текущая локальная реализация:** `crystal_platform_core` содержит глобальные учётные записи, организации, членство, аудит платформы, реестр размещений и журнал операций TDM. Бизнес-данные каждой организации находятся в её отдельной Tenant DB. Core-проверки пользователя и членства предшествуют выбору Tenant session.

**Целевая архитектура:** отдельная Platform Core DB для глобальных данных и отдельная Tenant DB для бизнес-данных каждой организации. Размещение баз на нескольких PostgreSQL-кластерах, маршрутизация, пулы, provisioning, миграции и перенос tenant должны управляться отдельной платформенной подсистемой Tenant Database Manager.

Локальный переход выполнен: отдельные базы, регистрация через очередь TDM, начальные схемы CRM/Tasks и установка WMS проверены на работающем PostgreSQL. В local/test используется FileSecretProvider; в staging/production — Vault. Файловые credentials хранятся в игнорируемом Git каталоге `storage/tdm-secrets` и не предназначены для production. Единица изоляции — организация.

## 7. Межпродуктовые отношения

Backend-срез универсальных межпродуктовых отношений подключён к CRM/Tasks-сущностям и базовым объектам WMS:

- typed-представление `tasks.task_deal_context` использует существующий `Task.deal_id`;
- typed providers читают Deal↔Company/Contact/Lead, Task↔Company/Contact/Lead, Company↔Contact через `ContactCompanyLink`, а также Lead↔Company/Contact;
- providers используют публичные query-функции продуктовых сервисов; relationship service не JOIN-ит внутренние таблицы чужих продуктов;
- typed FK и `ContactCompanyLink` остаются источниками истины и не дублируются в `product_relationships`;
- дополнительное generic-отношение `tasks.task_related_to_deal` хранится отдельно в `product_relationships`;
- API отношений и RelationshipPanel подключены к карточкам Company, Contact, Lead, Deal и Task; формы WMS используют общий контракт отношений;
- tenant policies, разрешения организации и права пользователя проверяются отдельно.

Read-only проверка Alembic на 28.12.2026 показала revision 0034_warehouse_product_entities (head). Миграция 0031 создаёт entitlement, installation и configuration tables; 0032 восстанавливает Event Delivery schema; 0033 выполняет legacy bootstrap CRM/Tasks; 0034 создаёт постоянные таблицы warehouses и warehouse_products. Миграцию 0034 применил пользователь. Автоматические тесты выполняются только в crystal_crm_test.

Product Registry использует доверенные code-based manifests; произвольный код и manifest из внешних источников не исполняются. Manifest фиксирует product/module contracts, версии, платформенную совместимость, зависимости, permissions, capabilities, события, navigation, configuration schema и relationship definitions. Runtime providers регистрируются отдельно из trusted application code. `tenant_product_installations` хранит manifest version и SHA-256 digest; несовместимый manifest блокирует активацию и доступ к API.

Entitlement (право использования), installation и activation — отдельные состояния. Отключение продукта сохраняет данные и отношения; обязательные зависимости не позволяют отключить продукт, пока зависимые продукты установлены. CRM/Tasks API защищены `require_product`; relationship service проверяет активность обеих сторон. Tenant configuration валидируется по manifest schema; секретные поля запрещены до появления отдельного secret store. Product Registry API: `/api/v1/catalog/products`, `/api/v1/organizations/current/products` и lifecycle/configuration команды.

Также реализованы delete lifecycle policies/tombstones, Archive/Restore, публичный typed/generic lifecycle history API, безопасное восстановление generic-связей и bounded retention/purge. Retention выполняется worker-ом по расписанию. Transactional Outbox/Inbox записывает событие в той же транзакции, что и бизнес-изменение; DB-backed worker распределяет доставки через SKIP LOCKED, поддерживает leases, retry/backoff, dead-letter и replay. Inbox UNIQUE `(consumer_code, event_id)` делает обработку идемпотентной. Production consumers пока не подключены; динамический UI-каталог и независимое управление модулями остаются следующими направлениями.

Настройки worker: `CRYSTAL_EVENT_WORKER_ENABLED`, `CRYSTAL_EVENT_WORKER_POLL_INTERVAL_SECONDS`, `CRYSTAL_EVENT_WORKER_BATCH_SIZE`, `CRYSTAL_EVENT_WORKER_MAX_ATTEMPTS`, `CRYSTAL_EVENT_WORKER_LEASE_SECONDS`, `CRYSTAL_EVENT_WORKER_RETRY_BASE_SECONDS`, `CRYSTAL_EVENT_WORKER_RETRY_MAX_SECONDS`, `CRYSTAL_EVENT_WORKER_SHUTDOWN_TIMEOUT_SECONDS`. Retention scheduler: `CRYSTAL_RELATIONSHIP_RETENTION_INTERVAL_SECONDS`.

Подробные технические решения и следующие этапы находятся в:

- `../Instructions/Спецификация универсальных межпродуктовых связей Crystal Platform.md`;
- `../Instructions/№ 01 — План работ Crystal Platform — 2026-12-28.md`;
- `../Instructions/Проект Tenant Database Manager Crystal Platform.md`;
- `../Instructions/_archive/2026-12-28/Отчёт реализации этапа 5 Crystal Platform — 2026-12-28.md`;
- `../Instructions/_archive/2026-12-28/Отчёт реализации этапа 6 Crystal Platform — 2026-12-28.md`;
- `../Instructions/_archive/2026-12-28/Отчёт исправления загрузки данных и Event Worker — 2026-12-28.md`.

## 8. Миграции и тесты

Миграции схемы выполняются только через Alembic.

```powershell
.\.venv\Scripts\python.exe -m app.platform_core.database_registry.migrate_core
.\.venv\Scripts\python.exe -m app.platform_core.database_registry.worker_main --local
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check app tests migrations
.\.venv\Scripts\ruff.exe format --check app tests migrations
.\.venv\Scripts\mypy.exe app
```

Core-миграции запускаются отдельной командой по `CRYSTAL_CORE_DATABASE_URL`; продуктовые Tenant-миграции выполняет Worker по реестру. Legacy Alembic chain не применяется к Core/Tenant DB. Любые изменения баз требуют разрешения оператора.

Интеграционный legacy-набор использует только `crystal_crm_test` либо проверенный `CRYSTAL_TEST_DATABASE_URL` и явно перекрывает Core URL из `.env`. Отдельный `tests_unit` не подключается к БД. Перед тестовым запуском подтвердите адрес тестовой базы. Не очищайте и не пересоздавайте её автоматически при обнаружении ошибок окружения.

Исторические результаты полного Backend Pytest: после этапа 5 — 138 passed; после этапа 6 — 146 passed; после исправления Event Delivery schema и legacy bootstrap — 147 passed; дополнительный repair test — 1 passed. Эти результаты предшествуют текущему WMS-коду и не подтверждают его полную регрессию. Alembic head по read-only проверке 28.12.2026 — 0034_warehouse_product_entities. Ruff и mypy проходили в рамках соответствующих исторических прогонов. Worker запускается из FastAPI lifespan; production consumers пока не зарегистрированы.

## 9. Дополнительные правила

- Не выводите секреты и содержимое `.env` в отчёты.
- Не выполняйте ручные DDL/DML вместо миграций.
- Не применяйте миграции и не меняйте постоянные базы без разрешения.
- Проверяйте tenant context и права на каждом endpoint.
- При изменении API обновляйте соответствующие схемы, тесты и пользовательскую/техническую документацию.
- Для анализа архитектуры и зависимостей используйте Graphify; проверяйте актуальность его индекса относительно локального рабочего дерева.


## 10. Локальный переход на отдельные базы организаций

Работающий локальный проект использует Core DB и отдельные базы организаций. Для разрешённого повторяемого перехода из прежней локальной `crystal_crm`:

```powershell
.\.venv\Scripts\python.exe -m app.platform_core.database_registry.local_transition
```

Утилита проверяет local окружение и loopback-адрес, требует административное подключение PostgreSQL через pgpass/PGSERVICE, применяет Core-миграции, переносит глобальные учётные записи и ставит подготовку Tenant DB в очередь Worker. Исходная база сохраняется. Бизнес-данные новых баз создаются заново, поэтому запуск требует разрешения на соответствующий переход.

После перехода `npm run dev` из корня запускает все три процесса. Для отдельного локального Worker используется `python -m app.platform_core.database_registry.worker_main --local`. В production флаг `--local` запрещён; используются отдельный процесс, Vault identity и явный `CRYSTAL_TDM_WORKER_ENABLED=true`.

Текущий результат и ограничения: [единый план](<../Instructions/№ 01 — План работ Crystal Platform — 2026-12-28.md>).

## Количественный учёт WMS 1.1.0

Backend реализует приход, расход, перемещение, инвентаризационную корректировку и сторно, явные резервы, точные количества, неизменяемые движения и согласованные остатки. Экраны этих операций ещё относятся к P1.3. Правила описаны в [доменной модели](<../Instructions/Доменная модель складского учёта Crystal Platform.md>), результаты — в [отчёте P1.2](<../Instructions/_archive/2026-12-29/Реализация количественного учёта WMS.md>).

Все пути ниже имеют префикс `/api/v1/warehouse`, требуют действующего access token, `X-Tenant-ID`, установленного активного WMS и соответствующего права. Владелец и администратор могут выполнять все операции; участник может готовить черновики и читать данные.

| Путь | Назначение |
| --- | --- |
| `POST /documents`, `GET /documents`, `GET /documents/{id}` | Создание черновика, список и карточка |
| `PUT /documents/{id}` | Изменение черновика с `expected_version` |
| `POST /documents/{id}/post`, `/reverse`, `/cancel` | Проведение, сторно, отмена черновика |
| `GET /documents/{id}/history` | История документа |
| `GET /balances`, `GET /movements` | Остатки и неизменяемые движения; фильтры склада/товара |
| `POST /reservations`, `POST /reservations/{id}/release`, `GET /reservations` | Создание, частичное освобождение и чтение резервов |
| `GET /units`, `POST /units`, `PUT /units/{id}` | Базовые единицы и точность до первого использования |

Для проведения/сторно и изменения резервов обязателен заголовок `Idempotency-Key`. Количества передаются десятичными строками, например `"1.250000"`; JSON-числа с плавающей точкой не принимаются. Проведение требует актуального `expected_version`, сторно и отмена — также непустой причины `reason`. Расход своего резерва задаётся списком `reservations` с `reservation_id`, `product_id`, `quantity` в команде проведения.

Обновление существующего WMS выполняется штатным `POST /api/v1/organizations/current/products/warehouse/upgrade` через отдельный Worker. В уже разрешённом локальном контуре `warehouse_0002` применена к одной проверочной организации; оригинальная `crystal_crm` этой складской миграцией не менялась. Исторический parent Warehouse baseline на CRM сохранён, но manifest WMS больше не требует активной CRM. Обновление продукта и предоставление entitlement остаются разными действиями.

Явная приёмка, которая создаёт помеченные тестовые объекты в указанной локальной организации:

```powershell
.\.venv\Scripts\python.exe -m deploy.warehouse_acceptance --tenant-id <UUID организации с WMS>
```

Скрипт проверяет `local`, локальные Core/Tenant DB и PostgreSQL:5434, не работает с внешними базами и не очищает данные. Старые API-тесты отдельно используют только `crystal_crm_test`: fixture подготавливает там снимок Warehouse schema и очищает его через TRUNCATE/CASCADE; историческая production-цепочка миграций не изменялась.
