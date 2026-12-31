# Отчёт реализации этапа 5 Crystal Platform — 28.12.2026

## 1. Итог

Этап 5 Transactional Outbox/Inbox реализован и проверен для текущего набора CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks endpoints.

Текущая реализация использует PostgreSQL как durable queue внутри модульного монолита. Отдельный Redis/Celery broker не добавлялся: для текущей топологии он не нужен. Worker запускается из FastAPI lifespan и штатно останавливается при shutdown.

Базовая реализация этапа 5 уже присутствовала в Git HEAD `811671e7d5e4f583a6c5335f2099cea79d381e4e` (коммит «Этап 5 Transactional Outbox/Inbox и worker»). В текущей работе она была проверена, усилена по retry/lease и дополнена тестами и актуализацией документации. Новый commit не создавался.

## 2. Контракт события

EventEnvelope версии 1 содержит:
- event_id, tenant_id;
- event_type и schema_version;
- occurred_at;
- producer;
- correlation_id и causation_id;
- JSON (JavaScript Object Notation — формат обмена структурированными данными) object payload.

`publish_event(session, ...)` проверяет тип события, producer, версию схемы и JSON (JavaScript Object Notation — формат обмена структурированными данными) payload, после чего добавляет OutboxEvent в текущую транзакцию. Самостоятельного commit нет. Поэтому rollback бизнес-операции откатывает и событие.

## 3. Хранилище и доставка

Миграция `0030_transactional_outbox_inbox` создаёт:

- `outbox_events` — неизменяемые события, записанные доменными сервисами.
- `event_deliveries` — отдельное состояние доставки каждому trusted consumer.
- `event_delivery_attempts` — история delivered, duplicate, retry, dead и lease_expired.
- `inbox_messages` — уникальный маркер успешной обработки.

Ключевые гарантии:
- Fanout и claim используют `FOR UPDATE SKIP LOCKED`.
- Lease позволяет повторно забрать delivery после аварийного завершения worker.
- Retry использует экспоненциальный backoff и ограничение max attempts.
- Истёкший lease фиксируется в журнале; если лимит попыток исчерпан, delivery переводится в dead, а не запускается бесконечно.
- Inbox имеет UNIQUE `(consumer_code, event_id)`.
- Inbox insert, handler side effects и delivery ACK фиксируются одной транзакцией.
- Ошибка handler откатывает его изменения и Inbox marker; состояние retry/dead фиксируется отдельной транзакцией.
- Replay dead delivery создаёт новый replay cycle. Успешный Inbox не удаляется, поэтому успешный side effect не повторяется.
- Downgrade миграции запрещён, пока в таблицах событий остаются данные.

Consumer registry исполняет только trusted handlers, зарегистрированные кодом приложения. Production consumers пока не подключены: реальные межпродуктовые обработчики появятся вместе с Product Registry и сценариями следующих продуктов.

## 4. Подключённые доменные события

События публикуются до commit соответствующего доменного изменения:

- `crm.deal.won` — сделка впервые переходит в won или создаётся на won stage.
- `tasks.task.completed` — задача создаётся или переводится в done.
- `entity.archived` и `entity.restored` — Archive/Restore Company, Contact, Lead, Deal и Task.
- `entity.deleted` — lifecycle hook физического удаления endpoint.
- `relationship.created` и `relationship.deleted` — generic relationships.

Payload содержит идентификаторы и минимальный контекст; полные доменные записи и персональные поля не копируются.

## 5. Worker и настройки

Worker находится в `backend/app/modules/events/worker.py`, запускается из FastAPI lifespan и использует общую фабрику AsyncSession.

Настройки:
- `CRYSTAL_EVENT_WORKER_ENABLED` — включение worker.
- `CRYSTAL_EVENT_WORKER_POLL_INTERVAL_SECONDS` — интервал polling, default 2 секунды.
- `CRYSTAL_EVENT_WORKER_BATCH_SIZE` — размер пакета, default 25.
- `CRYSTAL_EVENT_WORKER_MAX_ATTEMPTS` — предел попыток, default 8.
- `CRYSTAL_EVENT_WORKER_LEASE_SECONDS` — lease, default 60 секунд.
- `CRYSTAL_EVENT_WORKER_RETRY_BASE_SECONDS` — начальная задержка retry, default 5 секунд.
- `CRYSTAL_EVENT_WORKER_RETRY_MAX_SECONDS` — максимальная задержка retry, default 3600 секунд.
- `CRYSTAL_EVENT_WORKER_SHUTDOWN_TIMEOUT_SECONDS` — время graceful shutdown, default 15 секунд.
- `CRYSTAL_RELATIONSHIP_RETENTION_INTERVAL_SECONDS` — период запуска retention purge, default 3600 секунд.

Несколько процессов могут запускать worker одновременно: PostgreSQL locks и SKIP LOCKED распределяют работу. Worker также периодически вызывает `purge_configured_relationship_data()` из этапа 4.

Structured logs фиксируют запуск/остановку, dispatch, delivery counters, retry/dead и retention counters. `delivery_counts()` агрегирует состояние очереди, а event_delivery_attempts сохраняет историю каждой попытки.

## 6. Дополнительное усиление в текущей работе

- Разрешены dotted producer codes, включая `platform.relationships`; до исправления producer validation создание generic relationship завершалось ошибкой до commit.
- Claim учитывает max attempts при восстановлении истёкшего lease: исчерпавшая лимит зависшая доставка переводится в dead.
- Добавлена передача max_attempts из Settings в claim service.
- Исправлен timing test lease claim, чтобы available_at гарантированно наступал после dispatch.
- Проверен правильный HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) PATCH route для изменения сделки.
- Добавлен тест штатной остановки worker через stop event.
- Миграционные downgrade guard тесты изолируют Outbox events, чтобы проверять именно guards предыдущих миграций 0022, 0027 и 0028; отдельный тест проверяет защиту данных миграции 0030.

## 7. Проверки

- Полный последовательный backend Pytest: **138 passed, 1 warning in 238.76s**.
- Отдельный events + migrations прогон: **12 passed**.
- Ruff check: успешно.
- Ruff format --check: **152 files already formatted**.
- mypy: успешно, **97 source files**.
- compileall app/migrations: успешно.
- Alembic heads: `0030_transactional_outbox_inbox (head)`.
- `git diff --check`: успешно.
- Единственное предупреждение: StarletteDeprecationWarning об использовании httpx с starlette.testclient.

Frontend type-check/lint и production build не запускались: frontend-код в этапе 5 не изменялся.

## 8. База данных, Graphify и Git

- Alembic migration и полный Pytest выполнялись только на изолированной `crystal_crm_test`.
- Основная `crystal_crm` не очищалась, не пересоздавалась, не мигрировалась и не изменялась.
- Graphify snapshot соответствует Git HEAD `811671e7d5e4f583a6c5335f2099cea79d381e4e`; Graphify подтвердил определения OutboxEvent, publish_event, run_worker и вызовы publish_event из доменных сервисов.
- Незакоммиченные hardening-изменения текущей работы Graphify snapshot не включает; они проверены прямым чтением исходников и тестами.
- Незакоммиченные изменения пользователя сохранены.
- Во время итоговой проверки в working tree дополнительно появились изменения в `frontend/src/scss/components/quick-access.scss` и `frontend/src/scss/core/_theme.scss`. Они не относятся к этапу 5, не анализировались и не изменялись; сохранены без вмешательства.
- Новый commit не создавался.
- `node_modules` не анализировался; Vite не изучался.

## 9. Файлы текущих изменений

**Backend**
- `backend/app/modules/events/service.py` — producer validation, max attempts при claim и обработка истёкшего lease.
- `backend/app/modules/events/worker.py` — передача max attempts в claim.
- `backend/tests/test_events.py` — lease test, корректный PATCH, graceful shutdown.
- `backend/tests/test_migrations.py` — изоляция event rows при проверке downgrade guards.

**Документация**
- `README.md`
- `backend/README.md`
- `documentation/architecture.html`
- `documentation/database-architecture.html`
- `Instructions/Актуальные документы и план работ Crystal Platform.md`
- `Instructions/Архитектура ядра Crystal Platform.md`
- `Instructions/План реализации межпродуктовых связей Crystal Platform.md`
- `Instructions/Спецификация универсальных межпродуктовых связей Crystal Platform.md`

**Базовая реализация этапа 5 уже находится в HEAD 811671:** `backend/app/modules/events/{models.py,registry.py,schemas.py,service.py,worker.py}`, `backend/migrations/versions/0030_transactional_outbox_inbox.py`, FastAPI lifespan/configuration и доменные publishers CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks/Relationships.
