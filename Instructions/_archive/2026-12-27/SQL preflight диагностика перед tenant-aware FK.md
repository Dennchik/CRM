# SQL (Structured Query Language — язык запросов к реляционным базам данных) preflight: диагностика перед tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц)

Статус: read-only preflight выполнен на локальной БД crystal_crm; результаты зафиксированы ниже.
Дата: 27.12.2026.

## 1. Назначение и ограничения

Сценарий предназначен для PostgreSQL. Он выявляет межтенантные ссылки, назначения без Membership, исторические записи и наличие обязательных составных ключей перед подготовкой миграций.

- Только `SELECT`, CTE и чтение системного каталога PostgreSQL.
- Транзакция запускается в режиме `READ ONLY`.
- Не исправляет данные, не меняет ограничения и не удаляет строки.
- Выполнять сначала на копии/стенде; рабочую БД — только после согласования окна диагностики.
- Не считать неактивное Membership ошибкой: старые назначения должны сохраняться.
- Не считать отсутствие строки Membership допустимым состоянием назначения: это блокирующая проблема для FK (Foreign Key — внешний ключ, связывающий записи таблиц).

**Важно:** в моделях `Deal.owner_id` и `Task.owner_id` nullable и ссылаются напрямую на `users.id`; `DealParticipant.user_id` и `TaskParticipant.user_id` также ссылаются напрямую на users. У `TaskParticipant` уже есть составной FK (Foreign Key — внешний ключ, связывающий записи таблиц) на задачу по `(tenant_id, task_id)`. У Membership уже есть UNIQUE `(tenant_id, user_id)`. Это подтверждено локальными моделями и миграциями 0001, 0007, 0009, 0010, 0017.

## 2. Запуск

Для повторного запуска используйте SQL-клиент (Structured Query Language — язык запросов к реляционным базам данных), подключённый к нужной базе. В этой проверке сценарий запускался через backend virtualenv в отдельной транзакции PostgreSQL READ ONLY с последующим ROLLBACK.

```sql
BEGIN TRANSACTION READ ONLY;

-- сюда вставить запросы из раздела 3

COMMIT;
```

Если клиент сообщает, что транзакция не read-only, прекратить выполнение. Не запускать этот сценарий из приложения с автоматическим commit/DDL (Data Definition Language — язык определения структуры данных).

## 3. Диагностические запросы

### 3.1. Назначения ответственных и участников без Membership

Результат должен быть пустым. Неактивное Membership сюда намеренно не попадает: оно допустимо для сохранённых исторических назначений.

```sql
SELECT
    'deal_owner_without_membership' AS check_name,
    d.tenant_id,
    d.id AS source_id,
    d.owner_id AS user_id,
    NULL::uuid AS related_id
FROM deals d
LEFT JOIN memberships m
  ON m.tenant_id = d.tenant_id AND m.user_id = d.owner_id
WHERE d.owner_id IS NOT NULL AND m.id IS NULL

UNION ALL

SELECT
    'task_owner_without_membership',
    t.tenant_id, t.id, t.owner_id, NULL::uuid
FROM tasks t
LEFT JOIN memberships m
  ON m.tenant_id = t.tenant_id AND m.user_id = t.owner_id
WHERE t.owner_id IS NOT NULL AND m.id IS NULL

UNION ALL

SELECT
    'deal_participant_without_membership',
    dp.tenant_id, dp.id, dp.user_id, dp.deal_id
FROM deal_participants dp
LEFT JOIN memberships m
  ON m.tenant_id = dp.tenant_id AND m.user_id = dp.user_id
WHERE m.id IS NULL

UNION ALL

SELECT
    'task_participant_without_membership',
    tp.tenant_id, tp.id, tp.user_id, tp.task_id
FROM task_participants tp
LEFT JOIN memberships m
  ON m.tenant_id = tp.tenant_id AND m.user_id = tp.user_id
WHERE m.id IS NULL

ORDER BY check_name, tenant_id, source_id;
```

### 3.2. Неактивные Membership, на которые ещё есть назначения

Это ожидаемая категория, а не ошибка. Она показывает, где после деактивации нужно оставить назначение и проконтролировать уведомление руководителей.

```sql
WITH assignments AS (
    SELECT d.tenant_id, d.owner_id AS user_id, 'deal_owner'::text AS assignment_type,
           d.id AS source_id
    FROM deals d WHERE d.owner_id IS NOT NULL
    UNION ALL
    SELECT t.tenant_id, t.owner_id, 'task_owner', t.id
    FROM tasks t WHERE t.owner_id IS NOT NULL
    UNION ALL
    SELECT dp.tenant_id, dp.user_id, 'deal_participant', dp.id
    FROM deal_participants dp
    UNION ALL
    SELECT tp.tenant_id, tp.user_id,
           CASE tp.role WHEN 'helper' THEN 'task_helper' ELSE 'task_observer' END,
           tp.id
    FROM task_participants tp
)
SELECT
    m.tenant_id,
    m.user_id,
    m.role_code,
    m.is_active AS membership_is_active,
    u.is_active AS user_is_active,
    a.assignment_type,
    a.source_id
FROM memberships m
JOIN assignments a
  ON a.tenant_id = m.tenant_id AND a.user_id = m.user_id
JOIN users u ON u.id = m.user_id
WHERE m.is_active = false OR u.is_active = false
ORDER BY m.tenant_id, m.user_id, a.assignment_type, a.source_id;
```

### 3.3. Ссылки на CRM-сущности (Customer Relationship Management — система управления взаимоотношениями с клиентами) другого tenant

Результат должен быть пустым. Существующие обычные FK (Foreign Key — внешний ключ, связывающий записи таблиц) гарантируют наличие целевой строки, но не принадлежность этой строки тому же tenant.

```sql
SELECT 'deal_stage' AS check_name, d.tenant_id, d.id AS source_id,
       d.stage_id AS related_id, ps.tenant_id AS related_tenant_id
FROM deals d JOIN pipeline_stages ps ON ps.id = d.stage_id
WHERE d.tenant_id <> ps.tenant_id

UNION ALL
SELECT 'pipeline_stage_pipeline', ps.tenant_id, ps.id, p.id, p.tenant_id
FROM pipeline_stages ps JOIN pipelines p ON p.id = ps.pipeline_id
WHERE ps.tenant_id <> p.tenant_id

UNION ALL
SELECT 'deal_company', d.tenant_id, d.id, c.id, c.tenant_id
FROM deals d JOIN companies c ON c.id = d.company_id
WHERE d.company_id IS NOT NULL AND d.tenant_id <> c.tenant_id

UNION ALL
SELECT 'deal_contact', d.tenant_id, d.id, c.id, c.tenant_id
FROM deals d JOIN contacts c ON c.id = d.contact_id
WHERE d.contact_id IS NOT NULL AND d.tenant_id <> c.tenant_id

UNION ALL
SELECT 'deal_lead', d.tenant_id, d.id, l.id, l.tenant_id
FROM deals d JOIN leads l ON l.id = d.lead_id
WHERE d.lead_id IS NOT NULL AND d.tenant_id <> l.tenant_id

UNION ALL
SELECT 'contact_company_link_company', l.tenant_id, l.id, c.id, c.tenant_id
FROM contact_company_links l JOIN companies c ON c.id = l.company_id
WHERE l.tenant_id <> c.tenant_id

UNION ALL
SELECT 'contact_company_link_contact', l.tenant_id, l.id, c.id, c.tenant_id
FROM contact_company_links l JOIN contacts c ON c.id = l.contact_id
WHERE l.tenant_id <> c.tenant_id

UNION ALL
SELECT 'lead_company', l.tenant_id, l.id, c.id, c.tenant_id
FROM leads l JOIN companies c ON c.id = l.company_id
WHERE l.company_id IS NOT NULL AND l.tenant_id <> c.tenant_id

UNION ALL
SELECT 'lead_contact', l.tenant_id, l.id, c.id, c.tenant_id
FROM leads l JOIN contacts c ON c.id = l.contact_id
WHERE l.contact_id IS NOT NULL AND l.tenant_id <> c.tenant_id

UNION ALL
SELECT 'task_deal', t.tenant_id, t.id, d.id, d.tenant_id
FROM tasks t JOIN deals d ON d.id = t.deal_id
WHERE t.deal_id IS NOT NULL AND t.tenant_id <> d.tenant_id

UNION ALL
SELECT 'task_project', t.tenant_id, t.id, p.id, p.tenant_id
FROM tasks t JOIN projects p ON p.id = t.project_id
WHERE t.project_id IS NOT NULL AND t.tenant_id <> p.tenant_id

UNION ALL
SELECT 'task_company', t.tenant_id, t.id, c.id, c.tenant_id
FROM tasks t JOIN companies c ON c.id = t.company_id
WHERE t.company_id IS NOT NULL AND t.tenant_id <> c.tenant_id

UNION ALL
SELECT 'task_contact', t.tenant_id, t.id, c.id, c.tenant_id
FROM tasks t JOIN contacts c ON c.id = t.contact_id
WHERE t.contact_id IS NOT NULL AND t.tenant_id <> c.tenant_id

UNION ALL
SELECT 'task_lead', t.tenant_id, t.id, l.id, l.tenant_id
FROM tasks t JOIN leads l ON l.id = t.lead_id
WHERE t.lead_id IS NOT NULL AND t.tenant_id <> l.tenant_id

UNION ALL
SELECT 'task_tag_task', tt.tenant_id, tt.id, t.id, t.tenant_id
FROM task_tags tt JOIN tasks t ON t.id = tt.task_id
WHERE tt.tenant_id <> t.tenant_id

UNION ALL
SELECT 'task_tag_tag', tt.tenant_id, tt.id, tg.id, tg.tenant_id
FROM task_tags tt JOIN tags tg ON tg.id = tt.tag_id
WHERE tt.tenant_id <> tg.tenant_id

UNION ALL
SELECT 'task_participant_task', tp.tenant_id, tp.id, t.id, t.tenant_id
FROM task_participants tp JOIN tasks t ON t.id = tp.task_id
WHERE tp.tenant_id <> t.tenant_id

UNION ALL
SELECT 'deal_participant_deal', dp.tenant_id, dp.id, d.id, d.tenant_id
FROM deal_participants dp JOIN deals d ON d.id = dp.deal_id
WHERE dp.tenant_id <> d.tenant_id

UNION ALL
SELECT 'activity_deal', a.tenant_id, a.id, d.id, d.tenant_id
FROM activities a JOIN deals d ON d.id = a.deal_id
WHERE a.deal_id IS NOT NULL AND a.tenant_id <> d.tenant_id

UNION ALL
SELECT 'activity_company', a.tenant_id, a.id, c.id, c.tenant_id
FROM activities a JOIN companies c ON c.id = a.company_id
WHERE a.company_id IS NOT NULL AND a.tenant_id <> c.tenant_id

UNION ALL
SELECT 'activity_contact', a.tenant_id, a.id, c.id, c.tenant_id
FROM activities a JOIN contacts c ON c.id = a.contact_id
WHERE a.contact_id IS NOT NULL AND a.tenant_id <> c.tenant_id

UNION ALL
SELECT 'activity_lead', a.tenant_id, a.id, l.id, l.tenant_id
FROM activities a JOIN leads l ON l.id = a.lead_id
WHERE a.lead_id IS NOT NULL AND a.tenant_id <> l.tenant_id

UNION ALL
SELECT 'comment_deal', c.tenant_id, c.id, d.id, d.tenant_id
FROM comments c JOIN deals d ON d.id = c.deal_id
WHERE c.deal_id IS NOT NULL AND c.tenant_id <> d.tenant_id

UNION ALL
SELECT 'comment_company', c.tenant_id, c.id, co.id, co.tenant_id
FROM comments c JOIN companies co ON co.id = c.company_id
WHERE c.company_id IS NOT NULL AND c.tenant_id <> co.tenant_id

UNION ALL
SELECT 'comment_contact', c.tenant_id, c.id, co.id, co.tenant_id
FROM comments c JOIN contacts co ON co.id = c.contact_id
WHERE c.contact_id IS NOT NULL AND c.tenant_id <> co.tenant_id

UNION ALL
SELECT 'comment_lead', c.tenant_id, c.id, l.id, l.tenant_id
FROM comments c JOIN leads l ON l.id = c.lead_id
WHERE c.lead_id IS NOT NULL AND c.tenant_id <> l.tenant_id

ORDER BY check_name, tenant_id, source_id;
```

### 3.4. Целостность состава Comment и роли участников

Обычные CHECK-ограничения уже должны это обеспечивать. Запрос нужен как контроль фактического состояния и для диагностики, если схема БД расходится с миграциями.

```sql
SELECT c.id, c.tenant_id, c.deal_id, c.company_id, c.contact_id, c.lead_id,
       ((c.deal_id IS NOT NULL)::int
        + (c.company_id IS NOT NULL)::int
        + (c.contact_id IS NOT NULL)::int
        + (c.lead_id IS NOT NULL)::int) AS target_count
FROM comments c
WHERE ((c.deal_id IS NOT NULL)::int
     + (c.company_id IS NOT NULL)::int
     + (c.contact_id IS NOT NULL)::int
     + (c.lead_id IS NOT NULL)::int) <> 1;

SELECT id, tenant_id, deal_id, user_id, role
FROM deal_participants
WHERE role NOT IN ('participant', 'observer');

SELECT id, tenant_id, task_id, user_id, role
FROM task_participants
WHERE role NOT IN ('helper', 'observer');
```

### 3.5. Сводка истории комментариев и активностей

Этот запрос не удаляет данные и показывает объём истории по каждому типу связи. Snapshot названия целевой сущности в текущих моделях Comment/Activity отсутствует; поэтому по результатам нельзя автоматически считать историю полностью готовой к физическому удалению карточек.

```sql
SELECT 'comments.deal_id' AS relation, count(*) AS rows_total,
       count(*) FILTER (WHERE deal_id IS NOT NULL) AS linked_rows
FROM comments
UNION ALL
SELECT 'comments.company_id', count(*), count(*) FILTER (WHERE company_id IS NOT NULL)
FROM comments
UNION ALL
SELECT 'comments.contact_id', count(*), count(*) FILTER (WHERE contact_id IS NOT NULL)
FROM comments
UNION ALL
SELECT 'comments.lead_id', count(*), count(*) FILTER (WHERE lead_id IS NOT NULL)
FROM comments
UNION ALL
SELECT 'activities.deal_id', count(*), count(*) FILTER (WHERE deal_id IS NOT NULL)
FROM activities
UNION ALL
SELECT 'activities.company_id', count(*), count(*) FILTER (WHERE company_id IS NOT NULL)
FROM activities
UNION ALL
SELECT 'activities.contact_id', count(*), count(*) FILTER (WHERE contact_id IS NOT NULL)
FROM activities
UNION ALL
SELECT 'activities.lead_id', count(*), count(*) FILTER (WHERE lead_id IS NOT NULL)
FROM activities
ORDER BY relation;
```

### 3.6. Проверка составных UNIQUE, необходимых для будущих FK (Foreign Key — внешний ключ, связывающий записи таблиц)

Для будущих tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц) в качестве родительских таблиц рассматриваются companies, contacts, leads, pipelines, pipeline_stages, deals, projects, tags и tasks. Для tasks(tenant_id, id (Identifier — идентификатор объекта или записи)) составной UNIQUE уже существует. Остальным восьми таблицам такой ключ потребуется, если они остаются целевыми таблицами составных FK (Foreign Key — внешний ключ, связывающий записи таблиц).

Запрос проверяет валидный уникальный индекс ровно по (tenant_id, id (Identifier — идентификатор объекта или записи)). Проверяется индекс, а не только запись constraint: PostgreSQL допускает уникальный индекс как цель внешнего ключа.

```
WITH required(table_name) AS (
    VALUES
      ('companies'), ('contacts'), ('leads'), ('pipelines'),
      ('pipeline_stages'), ('deals'), ('projects'), ('tags'), ('tasks')
)
SELECT r.table_name
FROM required r
WHERE NOT EXISTS (
    SELECT 1
    FROM pg_index i
    JOIN pg_class t ON t.oid = i.indrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE n.nspname = current_schema()
      AND t.relname = r.table_name
      AND i.indisunique
      AND i.indisvalid
      AND i.indpred IS NULL
      AND i.indexprs IS NULL
      AND i.indnkeyatts = 2
      AND ARRAY(
          SELECT a.attname
          FROM unnest(i.indkey) WITH ORDINALITY AS k(attnum, ordinality)
          JOIN pg_attribute a
            ON a.attrelid = t.oid AND a.attnum = k.attnum
          WHERE k.ordinality <= i.indnkeyatts
          ORDER BY k.ordinality
      ) = ARRAY['tenant_id', 'id']::name[]
)
ORDER BY r.table_name;
```

Результат показывает только таблицы, которым не хватает составного уникального индекса. Он не означает наличие дублей: у всех перечисленных таблиц id (Identifier — идентификатор объекта или записи) уже является первичным ключом.

### 3.7. Проверка текущей версии Alembic

```
SELECT version_num FROM alembic_version;
```

Ожидаемая последняя ревизия по локальному каталогу миграций проекта: 0018_task_templates. Если БД показывает другую ревизию, сначала нужно сопоставить её с фактическим состоянием схемы. Не запускать миграции автоматически.

### 3.8. Результат фактического read-only запуска

Проверка выполнена 27.12.2026 на локальном окружении проекта:

- База: crystal_crm, адрес 127.0.0.1:5434, схема public.
- CRYSTAL_ENVIRONMENT: local.
- Транзакция PostgreSQL подтвердила transaction_read_only = on.
- По завершении выполнен ROLLBACK; изменений данных не было.
- Alembic revision: 0018_task_templates.

Результаты запросов:

| Проверка | Результат |
|---|---:|
| Назначения без Membership (3.1) | 0 строк |
| Неактивные Membership с назначениями (3.2) | 0 строк |
| Межтенантные ссылки (3.3) | 0 строк |
| Некорректное число target у Comment (3.4, запрос 1) | 0 строк |
| Некорректные роли DealParticipant (3.4, запрос 2) | 0 строк |
| Некорректные роли TaskParticipant (3.4, запрос 3) | 0 строк |
| Комментарии и активности (3.5) | 0 записей |
| Отсутствующие составные UNIQUE (3.6) | 8 таблиц |
| Alembic revision (3.7) | 0018_task_templates |

Составные уникальные ключи (tenant_id, id (Identifier — идентификатор объекта или записи)) отсутствуют у: companies, contacts, deals, leads, pipeline_stages, pipelines, projects, tags. У tasks такой ключ уже существует.

Количество строк в основных таблицах на момент проверки:

| Таблица | Строк |
|---|---:|
| organizations | 3 |
| users | 3 |
| memberships | 3 |
| companies | 2 |
| contacts | 1 |
| leads | 0 |
| deals | 1 |
| deal_participants | 1 |
| tasks | 1 |
| task_participants | 1 |
| activities | 0 |
| comments | 0 |

**Интерпретация:** среди проверенных существующих назначений и CRM-связей (Customer Relationship Management — система управления взаимоотношениями с клиентами) межтенантных конфликтов не обнаружено. Но база содержит небольшой объём тестовых/рабочих записей; результат относится только к этой локальной БД и не подтверждает состояние других окружений. Отсутствие комментариев и активностей означает, что сценарий не проверил реальные исторические данные для миграции истории.
### 3.7. Проверка текущей версии Alembic

```sql
SELECT version_num FROM alembic_version;
```

Ожидаемая последняя ревизия по локальному каталогу миграций проекта: `0018_task_templates`. Если БД показывает другую ревизию, сначала нужно сопоставить её с фактическим состоянием схемы. Не запускать миграции автоматически.

## 4. Что считать блокирующим результатом

| Проверка | Ожидаемый результат | Действие |
|---|---|---|
| Назначение без Membership | 0 строк | Любая строка блокирует добавление FK (Foreign Key — внешний ключ, связывающий записи таблиц); выяснить принадлежность и принять ручное решение |
| Межтенантная ссылка | 0 строк | Любая строка блокирует соответствующее FK (Foreign Key — внешний ключ, связывающий записи таблиц); не перепривязывать автоматически |
| Неактивное Membership с назначениями | Допустимо | Сохранить назначения; сверить процесс уведомления и ручного переназначения |
| Неверное число target у Comment | 0 строк | Разобрать до изменения модели истории |
| Составные UNIQUE | Отсутствующие ключи ожидаемы до миграции | Добавить в проект миграции после проверки данных |
| Alembic revision | Фактическая версия БД | Сверить с локальной последовательностью миграций |

## 5. Что не покрывает этот preflight

1. **Физическое удаление Membership.** Запрос показывает все ссылки из известных полей назначений, но не гарантирует, что в системе нет других доменных ссылок. Перед миграцией нужно завершить инвентаризацию всех таблиц, где хранится user_id в tenant-контексте.
2. **Удаление CRM-сущностей (Customer Relationship Management — система управления взаимоотношениями с клиентами) и история.** Сейчас Comment использует `ON DELETE CASCADE`, а CHECK требует ровно одну целевую ссылку. Просто заменить FK (Foreign Key — внешний ключ, связывающий записи таблиц) на SET NULL нельзя. Activity использует SET NULL, но snapshot названия сущности отсутствует. Нужна отдельная модель хранения target type и snapshot-названия; её нельзя выбирать одним SQL (Structured Query Language — язык запросов к реляционным базам данных) preflight.
3. **Уведомления.** В просмотренном backend identity_access service не найден lifecycle-метод деактивации Membership. Поиск по backend обнаружил только проверки `is_active` и тест деактивации, но не реализацию endpoint/service. Это не доказывает отсутствие другого механизма; требуется отдельная инвентаризация.
4. **Физическая схема БД.** Скрипт основан на локальных моделях и миграциях проекта, а не на live introspection. Поэтому сначала сверить Alembic revision и структуру таблиц.

## 6. Подтверждённые файлы-основания

- `backend/app/modules/identity_access/models.py` — Membership, UNIQUE `(tenant_id, user_id)`.
- `backend/app/modules/deals/models.py` — Deal, DealParticipant, PipelineStage.
- `backend/app/modules/tasks/models.py` — Task, TaskParticipant, TaskTag, Project, Tag.
- `backend/app/modules/activities/models.py` — Activity и Comment, включая текущие FK (Foreign Key — внешний ключ, связывающий записи таблиц) и CHECK.
- `backend/app/modules/leads/models.py`, `contacts/models.py`, `companies/models.py` — tenant-связи CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами).
- Миграции `0001_identity_access.py`, `0007_deals.py`, `0009_deal_participants.py`, `0010_tasks_activities.py`, `0017_task_projects_tags.py`.

Исходный код, миграции и данные не изменялись. SQL (Structured Query Language — язык запросов к реляционным базам данных) выполнен только в транзакции READ ONLY; изменения не фиксировались. Документ обновлён по фактическому результату и исправлен запрос проверки составных UNIQUE.
