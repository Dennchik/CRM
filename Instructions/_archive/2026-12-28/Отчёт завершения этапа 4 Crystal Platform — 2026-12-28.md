# Отчёт завершения этапа 4 Crystal Platform — 28.12.2026

## 1. Итог

Этап 4 закрыт для текущего набора CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks endpoints. Выполнены lifecycle физического удаления, Archive/Restore, публичная история отношений, безопасное восстановление generic-связей и bounded retention/purge.

Периодический запуск purge намеренно не добавлялся как отдельный scheduler: он будет подключён к платформенному worker на этапе 5 Outbox/Inbox.

## 2. Подтверждённые контракты

- Физическое удаление использует source/target policies RESTRICT, PRESERVE_TOMBSTONE и DETACH; typed FK (Foreign Key — внешний ключ, связывающий записи таблиц) и ContactCompanyLink остаются источниками истины.
- Archive/Restore — отдельное состояние от физического удаления. Архивирование не очищает и не меняет существующие отношения.
- `GET /relationship-lifecycle-history` читает typed/generic историю в tenant context и скрывает событие, если пользователь не имеет доступа к обеим сторонам.
- Tombstone previews строятся по allowlist snapshot v1 и не предоставляют маршрут удалённого endpoint.
- `POST /relationships/{id}/restore` требует восстановленных endpoint и повторно проверяет tenant, permissions, policy, definition version, duplicate и cardinality.
- Retention по умолчанию — 2555 дней (7 лет), пакет — 500 строк. Значения управляются `CRYSTAL_RELATIONSHIP_HISTORY_RETENTION_DAYS` и `CRYSTAL_RELATIONSHIP_RETENTION_BATCH_SIZE`.
- Purge использует `FOR UPDATE SKIP LOCKED`, не выполняет commit самостоятельно и не удаляет активные PRESERVE_TOMBSTONE-связи, пока tombstone нужен для живой связи.

## 3. Реализация в этой работе

- Добавлен `backend/app/modules/relationships/retention.py`: bounded purge lifecycle events и soft-deleted generic relationships, а также вызов с платформенными настройками.
- Добавлены retention settings в `backend/app/core/config.py`.
- Добавлены индексы retention в relationship ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) metadata и migration `0029_relationship_retention.py`.
- Добавлены интеграционные тесты retention: очистка просроченной DETACH-записи, защита активного tombstone, проверка ограничений параметров.
- Исправлено сужение типов в публичной lifecycle history service для строгого mypy.
- Обновлены migration tests под Alembic head 0029.
- Существующие history API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), migration 0028 и UI (User Interface — пользовательский интерфейс) RelationshipPanel проверены и зафиксированы в актуальном плане и спецификации; дублирующие API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) или журнал не создавались.

## 4. Проверки

- Полный последовательный backend Pytest: **131 passed, 1 warning in 170.74s**.
- Отдельный relationship + retention прогон: **24 passed**.
- Ruff check: успешно.
- Ruff format --check: успешно, 144 файла.
- mypy: успешно, 91 source file.
- compileall: успешно.
- Frontend type-check: успешно.
- Frontend lint: 0 warnings, 0 errors.
- Alembic heads/current: `0029_relationship_retention (head)`.
- `git diff --check`: успешно.
- Единственное предупреждение Pytest: StarletteDeprecationWarning об использовании httpx с starlette.testclient.

Production build и визуальная проверка браузером не выполнялись.

## 5. База данных и Git

- Alembic upgrade и полный Pytest выполнялись только на изолированной `crystal_crm_test`.
- Основная `crystal_crm` не очищалась, не пересоздавалась, не проверялась миграциями и не изменялась.
- Незакоммиченные изменения пользователя сохранены.
- Коммит не создавался.
- Graphify использован для анализа архитектурных связей; его snapshot не включает текущие незакоммиченные файлы, поэтому новые реализации сверялись прямым чтением исходников и тестами.
- `node_modules` не анализировался; Vite не изучался.

## 6. Следующий этап

Этап 4 закрыт. Следующий этап по плану — этап 5 Transactional Outbox/Inbox. В его рамках следует подключить периодический запуск `purge_configured_relationship_data()` к реальному worker, не создавая параллельный scheduler.
