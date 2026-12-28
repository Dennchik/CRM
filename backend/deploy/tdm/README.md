# Изолированный контур Tenant Database Manager

Пошаговая [приёмка на изолированном контуре](ACCEPTANCE.md) описывает подготовку, предварительную проверку конфигурации, испытания и критерии результата. Сценарий подготовлен, работающая инфраструктура ещё не проверена.

## Разделение процессов

API и TDM Worker запускаются как разные процессы/сервисы из одного Backend-образа:

- API использует `api.env` и всегда запускается с `CRYSTAL_TDM_WORKER_ENABLED=false`.
- TDM Worker использует `worker.env` и запускается командой из каталога `backend`:

```powershell
python -m app.platform_core.database_registry.worker_main
```

Команда для API остаётся штатной командой запуска FastAPI. API намеренно завершает startup с явной ошибкой, если ему передали `CRYSTAL_TDM_WORKER_ENABLED=true`: привилегированный worker нельзя незаметно запустить внутри веб-процесса.

Постановка регистрации организации и установки/обновления продуктовой схемы не требует `CRYSTAL_TDM_WORKER_ENABLED=true` в API. Этот флаг отвечает только за запуск отдельного Worker; API записывает задания в Core DB. Если Worker остановлен, задания ожидают обработки. Перед обработкой Worker явно регистрирует каталог встроенных продуктов.

## Граница привилегий

- API DB identity имеет доступ к Core Registry и не получает PostgreSQL superuser credentials.
- TDM Worker получает отдельную Core DB identity и отдельную Vault Agent identity.
- Cluster provisioning credentials хранятся только в Vault; worker получает их по `DatabaseCluster.provisioning_secret_ref`.
- Vault policy worker ограничивается TDM secret paths; API identity не должна иметь delete/write на provisioning secrets. Для Core registration API нужны create/update на migration/runtime secrets внутри выделенного tenant prefix и delete для отката созданных им секретов; чтения runtime secrets достаточно только для сценариев уже подготовленных организаций.
- S3 bucket и KMS key выделяются под TDM backups; включены versioning и Object Lock.
- API и worker не должны использовать один статический Vault token.
- В конфигурации не хранить реальные пароли, Vault tokens или AWS credentials. Использовать workload identity/Vault Agent и IAM role.

## Изолированная приёмочная среда

`isolated-worker.env.example` — шаблон для отдельного окружения. Перед использованием оператор создаёт:

1. Отдельную Core PostgreSQL DB `crystal_core_tdm_isolated` и отдельный PostgreSQL cluster для Tenant DB.
2. Vault test identity, KV v2 mount/prefix и секреты provisioning/migration/runtime с непроизводственными credentials.
3. Отдельный S3 bucket с versioning + Object Lock и отдельный non-production KMS key.
4. IAM policy только на тестовые bucket/key.
5. PostgreSQL 15+ и совместимые `pg_dump`/`pg_restore` binaries на worker host.
6. Отдельные DNS/network policies: worker → Core DB, Vault, S3/KMS, test PostgreSQL; API → Core DB и Vault с tenant-secret правами, соответствующими разрешённым сценариям.

API для этого контура настраивается отдельно по `isolated-api.env.example` с тем же Core DB, что и у isolated Worker, но с `CRYSTAL_TDM_WORKER_ENABLED=false` и отдельной Vault identity. Для чтения готового tenant достаточно read runtime secret; для проверки регистрации разрешите создание migration/runtime secrets и их удаление при откате только в изолированном tenant prefix.

При регистрации Worker последовательно создаёт общую схему Tenant DB, устанавливает схемы стартовых продуктов по проверенным manifests и создаёт начальные данные. В текущем каталоге стартуют CRM/Tasks, а WMS не подключается автоматически. Организация становится активной только после успешного начального заполнения.

## Проверки без базы данных

Из каталога `backend`:

```powershell
py -3.13 -B -m unittest discover -s tests_unit -p 'test_tdm_*.py' -v
```

Набор использует стандартную библиотеку Python и не загружает миграционные фикстуры `tests/conftest.py`. Он проверяет выбор стартовых схем, зависимости, применённые предки ревизий, порядок регистрации и предварительный контроль конфигурации. Это не проверка действующих API, PostgreSQL, Vault или Worker-процесса. Интеграционные тесты, применяющие миграции или очищающие данные, требуют отдельного разрешения.

Скрипт [preflight.py](preflight.py) проверяет только настройки окружения API/Worker, не подключается к сервисам и не выводит секреты. Команды и ограничения приведены в [сценарии приёмки](ACCEPTANCE.md).

## Порядок подготовки и проверки

1. Создать инфраструктуру и секреты с суффиксом/префиксом isolated/test.
2. Заполнить шаблоны через secret injection платформы развертывания; не копировать секреты в репозиторий.
3. Применить Core и Tenant baseline migrations только к изолированным БД после отдельного разрешения.
4. Запустить API и worker отдельными сервисами.
5. Проверить сначала validate, затем backup/restore на тестовом tenant.
6. Move и decommission проверять только на одноразовых тестовых базах с отдельным approval.
7. Зафиксировать результаты и только после этого планировать подключение production.

Никакая БД, Vault, S3 или worker не создаётся этим шаблоном автоматически. Текущая работа добавляет код запуска и воспроизводимые конфигурационные профили, но не запускает процессы, не применяет миграции и не обращается к внешним инфраструктурам.

## Административный API

Базовый путь: `/api/v1/platform/tdm`. В `CRYSTAL_TDM_PLATFORM_ADMIN_USER_IDS` указываются UUID Core-пользователей через запятую. Роли tenant owner/admin не предоставляют платформенный доступ.

Каждый запрос создания операции обязан передавать `Idempotency-Key`. Для decommission дополнительно нужен access token второго оператора в заголовке `X-TDM-Approver-Authorization: Bearer ...`; это должен быть другой пользователь из настроенного Platform Operator allowlist. Bearer tokens нельзя записывать в логи.

API предоставляет журнал и просмотр операций, validate, backup, restore, move, decommission, retry и cancel. Перед постановкой restore/decommission проверяется успешный artifact того же tenant placement. Decommission поддерживает текущую БД неактивной организации и прежнюю source DB после успешного move. UUID операций restore/move и имена целевых БД детерминированно формируются из scoped idempotency key.
