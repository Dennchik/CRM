# Локальный переход на Core и базы организаций

**Дата:** 29.12.2026.

## Результат

Локальный проект работает с отдельной `crystal_platform_core` и четырьмя Tenant DB (Database — база данных). Три исходные организации перенесены с сохранением глобальных учётных записей, членства и сессий; четвёртая создана обычной регистрацией через HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) и отдельный Worker. Бизнес-данные новых баз созданы заново с разрешения пользователя. Исходная `crystal_crm` сохранена как legacy-источник.

API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), TDM (Tenant Database Manager — менеджер баз данных организаций) Worker и Frontend запускаются общей командой `npm run dev`. Проверены `http://127.0.0.1:8001/api/v1/health/ready` и `http://localhost:5174/`; оба возвращают 200. Страница `/platform/tdm` открыта в браузере: журнал отображает шесть успешных операций. Проверены дерево доступности и снимок страницы; полная визуальная приёмка всех экранов не выполнялась. На форме замечены автозаполнение UUID (Universally Unique Identifier — универсальный уникальный идентификатор)/токена сохранёнными реквизитами браузера и слабый контраст заголовка; эти замечания к интерфейсу остаются открытыми.

Применены:

- Core: `core_0001`.
- Tenant DB (Database — база данных) исходных организаций: `tenant_0001 → crm_0001 → tasks_0001`.
- Проверочная организация: те же схемы и дополнительно `warehouse_0001` после отдельного entitlement/install/activate; при продолжении P1.2 применена `warehouse_0002`.

WMS (Warehouse Management System — система управления складом) не включался исходным организациям по умолчанию. Backend документов, движений, остатков и резервов реализован в последующем P1.2; пользовательские экраны P1.3 ещё не созданы.

## Разрешения и работа с доступом

Пользователь явно разрешил переделку текущей локальной базы, миграции и удаление тестовых данных. Позднее отдельно разрешил восстановить доступ к локальному PostgreSQL 18 на порту 5434 через Windows UAC и краткие перезапуски службы.

Пароль администратора изменён локальной процедурой. Исходный `pg_hba.conf` восстановлен; PostgreSQL 18 запущен, подключение с сохранённым паролем проверено. PostgreSQL 16 не изменялся. Пароли, токены, содержимое `.env` и файлов credentials в отчёт не включены.

## Выполненные исправления

1. Core baseline содержал слишком длинное имя FK (Foreign Key — внешний ключ, связывающий записи таблиц), из-за которого PostgreSQL не принимал миграцию. Имя согласованно сокращено в миграции и ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных).
2. Параметры PostgreSQL `format()` при построении DDL (Data Definition Language — язык определения структуры данных) ролей явно приведены к text; устранена ошибка создания migration/runtime roles через asyncpg.
3. Core Organization/User сохраняются до Membership/Placement, а installation — до product configuration. Устранены реальные FK-ошибки (Foreign Key — внешний ключ, связывающий записи таблиц) регистрации и установки.
4. Local/test используют общий FileSecretProvider с атомарным сохранением, проверкой границ пути и исключением из Git. Staging/production сохраняют Vault adapter.
5. Tenant events и retention обрабатываются по ready-базам активных организаций; ошибка одной базы не прекращает обход остальных. Отдельный Core Outbox ещё не реализован.
6. Локальный Worker запускается отдельно и изолирован от console interrupt при reload Uvicorn в Windows.
7. Root migrate-команда применяет Core chain, а Tenant/product migrations выполняются Worker. Тестовые фикстуры явно перекрывают Core URL (Uniform Resource Locator — адрес ресурса в сети) из `.env`, чтобы legacy-тесты не попадали в действующий Core.
8. Общий dev-запуск переведён с общей консоли concurrently на `deploy/dev.py`. Supervisor отслеживает исходники и перезапускает только API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) без встроенного Windows reloader, проверяет занятость порта и завершает деревья процессов при остановке; интерфейс и Worker сохраняются при обновлении API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами).

## Проверки на работающем приложении

| Сценарий | Результат |
| --- | --- |
| Core migration и подготовка трёх исходных организаций | Применены; три provision operations завершились succeeded |
| Профиль, организация, продукты, CRM-воронки (Customer Relationship Management — система управления взаимоотношениями с клиентами), компании, задачи | HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) 200 |
| Создание компании и задачи | HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) 201 |
| Подмена tenant context чужой организацией | HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) 403 |
| Обычная регистрация новой организации | HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) 202; отдельный Worker создал БД/схемы; продукты затем доступны с 200 |
| Validate четырёх Tenant DB (Database — база данных) | Identity, роли и версии подтверждены; runtime privileges valid |
| Подключение runtime role к собственной БД | Успешно |
| Подключение тех же credentials к другой Tenant DB (Database — база данных) и Core | Отклонено; validate подтвердил отсутствие CONNECT к другим managed DB (Database — база данных) |
| WMS (Warehouse Management System — система управления складом): entitlement → HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) install → migration → activate | Успешно только в проверочной организации |
| Общий dev-запуск после очистки дублирующих процессов | API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), Worker и Frontend работают |
| Reload API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) | Worker сохранил свои PID и выполнил новую validate operation: HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) 202 → succeeded |
| Reload API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) после исправления общего запуска | Новый server process запущен; Frontend и API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) отвечают 200, PID Worker сохранены |
| Завершение одного сервиса под supervisor | После остановки web завершились все проверенные дочерние процессы API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/Worker/web; общий запуск повторно выполнен |

Проверки первого этапа перехода: **54 unit tests passed**, Ruff исправленных модулей и нового скрипта запуска — успешно, mypy — без ошибок в 24 исходных файлах, включая supervisor. Проверены 39 относительных ссылок этого отчёта, 19 уникальных HTML (HyperText Markup Language — язык разметки веб-страниц) ID (Identifier — идентификатор объекта или записи) и 5 ссылок страницы архитектуры БД; ошибок не найдено. `git diff --check` не обнаружил ошибок пробелов. Полный legacy Backend suite после перехода не запускался; исторические 156 passed не выдаются за новый результат.

## Файлы реализации и запуска

- [.gitignore](../../../.gitignore): исключение локального хранилища credentials.
- [config.py](../../../backend/app/core/config.py): локальный путь секретов и timeout остановки Event Worker.
- [main.py](../../../backend/app/main.py): выбор tenant-aware Event Worker при Core routing.
- [register_organization.py](../../../backend/app/application/identity_access/register_organization.py): Core-модели, порядок flush и начальное заполнение после готовности схем.
- [Product Registry service.py](../../../backend/app/modules/product_registry/service.py): каталог, условия постановки миграций и корректный порядок установки/configuration.
- [secrets.py](../../../backend/app/platform_core/database_registry/secrets.py): FileSecretProvider для local/test.
- [runtime.py](../../../backend/app/platform_core/database_registry/runtime.py): выбор локального или production adapter.
- [models.py](../../../backend/app/platform_core/database_registry/models.py): согласованное имя FK (Foreign Key — внешний ключ, связывающий записи таблиц).
- [operations.py](../../../backend/app/platform_core/database_registry/operations.py): типизированная проверка heartbeat/complete через RETURNING.
- [provisioner.py](../../../backend/app/platform_core/database_registry/provisioner.py): стартовые схемы, типы SQL-параметров (Structured Query Language — язык запросов к реляционным базам данных) и проверка применённых ревизий.
- [lifecycle.py](../../../backend/app/platform_core/database_registry/lifecycle.py): передача готовых схем, SQL-параметры (Structured Query Language — язык запросов к реляционным базам данных) и типизация lifecycle operations.
- [migrations.py](../../../backend/app/platform_core/database_registry/migrations.py): проверка стартовых dependencies и предков записанных ревизий.
- [registration.py](../../../backend/app/platform_core/database_registry/registration.py): порядок baseline → products → seed.
- [resolver.py](../../../backend/app/platform_core/database_registry/resolver.py): внутренний маршрут фонового обработчика к ready Tenant DB (Database — база данных).
- [worker.py](../../../backend/app/platform_core/database_registry/worker.py): подключение нового порядка регистрации и форматирование обработчиков.
- [worker_main.py](../../../backend/app/platform_core/database_registry/worker_main.py): bootstrap каталога, локальный запуск и изоляция Windows-консоли.
- [local_transition.py](../../../backend/app/platform_core/database_registry/local_transition.py): выполненный переход локального проекта с сохранением Identity и постановкой provision operations.
- [migrate_core.py](../../../backend/app/platform_core/database_registry/migrate_core.py): явная Core migration-команда.
- [tenant_worker.py](../../../backend/app/modules/events/tenant_worker.py): обход отдельных Tenant DB (Database — база данных) для событий и retention.
- [Core baseline](../../../backend/migrations_core/versions/0001_platform_core_baseline.py): исправлен PostgreSQL identifier limit.
- [conftest.py](../../../backend/tests/conftest.py): изоляция legacy-тестов от действующего Core URL (Uniform Resource Locator — адрес ресурса в сети).
- [test_local_secrets.py](../../../backend/tests_unit/test_local_secrets.py): общие credentials независимых instances, update/delete, запрет выхода за путь, разные dotted refs и запрет production.
- [pyproject.toml (Tom's Obvious Minimal Language — формат конфигурационных файлов)](../../../backend/pyproject.toml): отдельный unit-набор и настройка анализа нетипизированных boto-модулей.
- [package.json (JavaScript Object Notation — формат обмена структурированными данными)](../../../package.json): общий запуск трёх процессов, отдельный Worker и Core migrate.
- [dev.py](../../../backend/deploy/dev.py): совместный запуск с изоляцией консолей и остановкой деревьев процессов.
- [.env.example](../../../backend/.env.example): параметры Core/Worker/local storage без реальных секретов.
- [configure_local_admin.ps1](../../../backend/deploy/tdm/configure_local_admin.ps1): локальное окно ввода PostgreSQL credentials без передачи в чат.
- [reset_local_admin.ps1](../../../backend/deploy/tdm/reset_local_admin.ps1): разрешённое восстановление доступа PostgreSQL 18 с возвратом исходных правил.

Предварительно подготовленные [bootstrap.py](../../../backend/deploy/tdm/bootstrap.py), [preflight.py](../../../backend/deploy/tdm/preflight.py), [test_tdm_bootstrap.py](../../../backend/tests_unit/test_tdm_bootstrap.py) и [test_tdm_preflight.py](../../../backend/tests_unit/test_tdm_preflight.py) отформатированы Ruff; скрипт изолированного bootstrap не применялся к текущей базе.

Изменены локальный `backend/.env`, пользовательский `pgpass.conf` и создано локальное хранилище credentials. Они не включаются в Git; их содержимое не публикуется. Исходники Frontend, изменявшиеся параллельно вне этой задачи, не перезаписывались.

## Документация

- [AGENTS.md](../../../AGENTS.md): подтверждённое локальное состояние баз вместо устаревшего общего механизма.
- [README.md](../../../README.md): фактическое размещение и команды запуска.
- [Backend README](../../../backend/README.md): Core migration, Worker и локальный переход.
- [Архитектура ядра](<../../Архитектура ядра Crystal Platform.md>): текущая локальная реализация и исторические срезы.
- [Спецификация TDM (Tenant Database Manager — менеджер баз данных организаций)](<../../Проект Tenant Database Manager Crystal Platform.md>): раздел 25 с работающим локальным контуром.
- [Единый план](<../../№ 01 — План работ Crystal Platform — 2026-12-28.md>): применённые миграции и проверенные сценарии.
- [HTML-архитектура (HyperText Markup Language — язык разметки веб-страниц) БД](../../../documentation/database-architecture.html): текущая Core/Tenant-модель и владение Product Registry state.
- Настоящий отчёт: подтверждённый результат перехода и ограничения.

## Незавершённые работы

Результат не означает завершение всего продуктового плана. Остаются Core Outbox, реальные event consumers, production Vault/S3 (Simple Storage Service — интерфейс объектного хранилища данных)/KMS (Key Management Service — сервис управления криптографическими ключами) и эксплуатационные backup/restore/move/decommission, нагрузочная проверка пулов, полная регрессия API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), динамическая навигация продуктов и пользовательские экраны WMS (Warehouse Management System — система управления складом). Backend количественного учёта уже реализован; см. [отчёт P1.2](<Реализация количественного учёта WMS.md>). Следующие работы выполняются по единому плану, без объявления ещё отсутствующих функций готовыми.
