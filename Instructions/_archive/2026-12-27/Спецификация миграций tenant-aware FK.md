# Спецификация миграций tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц) Crystal

**Статус:** исходный проект миграций реализован в коде и применён к локальной БД; актуальное состояние зафиксировано в разделе 14. Разделы 2–13 сохраняют историю проектирования и результаты первоначального анализа, но при расхождении приоритет имеет раздел 14.  
**Актуальная база проверки:** Graphify snapshot `74b4e0eb9dbeab8c31e076073c70124d0ad93f89`; локальная PostgreSQL 18.7, Alembic revision `0022_history_snapshots`, проверка каталога `pg_constraint` в READ ONLY от 27.12.2026.  
**Изменения текущего этапа:** обновлён только этот документ. Исходный код, Alembic migrations и база данных не изменялись.

## 1. Цель и границы

Обеспечить ограничениями PostgreSQL, чтобы любая ссылка между tenant-сущностями указывала на запись той же организации. Для назначений сотрудников использовать Membership, а не прямую ссылку на User.

Правила, которые считаются согласованными:
- деактивация Membership не удаляет назначения;
- назначение на неактивного участника сохраняется до ручной обработки;
- новые назначения на неактивное Membership запрещаются сервисным слоем;
- физическое удаление Membership запрещено, пока существуют назначения;
- история активностей и комментариев сохраняется после удаления CRM-сущности (Customer Relationship Management — система управления взаимоотношениями с клиентами); ссылка снимается, название сущности остаётся снимком;
- исходный код и миграции не менять до отдельного подтверждения.

Вне объёма: миграции/реализация уведомлений о неразобранных назначениях, изменения UI (User Interface — пользовательский интерфейс), общая реорганизация транзакций и другие доменные улучшения.

## 2. Подтверждённое состояние

### 2.1 Составные ключи

Локальный preflight подтвердил отсутствие UNIQUE по `(tenant_id,id)` у восьми родительских таблиц:
- companies
- contacts
- deals
- leads
- pipeline_stages
- pipelines
- projects
- tags

Уже существуют:
- `tasks(tenant_id,id)` — `uq_tasks_tenant_id_id`;
- `memberships(tenant_id,user_id)` — `uq_memberships_tenant_user`.

Membership не нужен дополнительный UNIQUE по `(tenant_id,id)` для предложенных ниже ссылок: назначение хранит user_id, а ключ членства — пара tenant_id/user_id.

### 2.2 Текущие связи, подтверждённые моделями и миграциями

| Таблица/колонка | Текущая ссылка | Nullable | Текущее ON DELETE |
|---|---|---:|---|
| contact_company_links.company_id | companies.id (Identifier — идентификатор объекта или записи) | нет | CASCADE |
| contact_company_links.contact_id | contacts.id (Identifier — идентификатор объекта или записи) | нет | CASCADE |
| leads.company_id | companies.id (Identifier — идентификатор объекта или записи) | да | SET NULL |
| leads.contact_id | contacts.id (Identifier — идентификатор объекта или записи) | да | SET NULL |
| pipeline_stages.pipeline_id | pipelines.id (Identifier — идентификатор объекта или записи) | нет | CASCADE |
| deals.stage_id | pipeline_stages.id (Identifier — идентификатор объекта или записи) | нет | RESTRICT |
| deals.company_id | companies.id (Identifier — идентификатор объекта или записи) | да | SET NULL |
| deals.contact_id | contacts.id (Identifier — идентификатор объекта или записи) | да | SET NULL |
| deals.lead_id | leads.id (Identifier — идентификатор объекта или записи) | да | SET NULL |
| deals.owner_id | users.id (Identifier — идентификатор объекта или записи) | да | SET NULL |
| deal_participants.deal_id | deals.id (Identifier — идентификатор объекта или записи) | нет | CASCADE |
| deal_participants.user_id | users.id (Identifier — идентификатор объекта или записи) | нет | CASCADE |
| tasks.owner_id | users.id (Identifier — идентификатор объекта или записи) | да | SET NULL |
| tasks.deal_id | deals.id (Identifier — идентификатор объекта или записи) | да | SET NULL |
| tasks.project_id | projects.id (Identifier — идентификатор объекта или записи) | да | SET NULL |
| tasks.company_id | companies.id (Identifier — идентификатор объекта или записи) | да | SET NULL |
| tasks.contact_id | contacts.id (Identifier — идентификатор объекта или записи) | да | SET NULL |
| tasks.lead_id | leads.id (Identifier — идентификатор объекта или записи) | да | SET NULL |
| task_tags.task_id | tasks.id (Identifier — идентификатор объекта или записи) | нет | CASCADE |
| task_tags.tag_id | tags.id (Identifier — идентификатор объекта или записи) | нет | CASCADE |
| task_participants.task_id | (tenant_id,task_id) → tasks(tenant_id,id (Identifier — идентификатор объекта или записи)) | нет | CASCADE |
| task_participants.user_id | users.id (Identifier — идентификатор объекта или записи) | нет | CASCADE |
| activities.deal_id/company_id/contact_id/lead_id | соответствующие id (Identifier — идентификатор объекта или записи) | да | SET NULL |
| comments.deal_id/company_id/contact_id/lead_id | соответствующие id (Identifier — идентификатор объекта или записи) | да | CASCADE |

Все перечисленные tenant-сущности наследуют tenant_id из TenantEntityMixin. Tenant_id дочерних записей отдельно ссылается на organizations.id (Identifier — идентификатор объекта или записи) с CASCADE. Таблица `task_templates` также имеет tenant_id, но не содержит ссылок на другие CRM-сущности (Customer Relationship Management — система управления взаимоотношениями с клиентами); `audit_log` имеет nullable tenant context и рассматривается отдельно. Полная классификация приведена в разделе 13.

**Важно:** фактические имена существующих FK (Foreign Key — внешний ключ, связывающий записи таблиц) получены из PostgreSQL catalog и зафиксированы в разделе 12.3. Перед каждой миграцией их всё равно необходимо сверить с целевой БД, поскольку окружения могут отличаться. Имена новых ограничений ниже — целевые стабильные имена.

## 3. Составные UNIQUE, этап A

Добавить ограничения:

| Таблица | Колонки | Имя |
|---|---|---|
| companies | (tenant_id, id (Identifier — идентификатор объекта или записи)) | uq_companies_tenant_id_id |
| contacts | (tenant_id, id (Identifier — идентификатор объекта или записи)) | uq_contacts_tenant_id_id |
| deals | (tenant_id, id (Identifier — идентификатор объекта или записи)) | uq_deals_tenant_id_id |
| leads | (tenant_id, id (Identifier — идентификатор объекта или записи)) | uq_leads_tenant_id_id |
| pipeline_stages | (tenant_id, id (Identifier — идентификатор объекта или записи)) | uq_pipeline_stages_tenant_id_id |
| pipelines | (tenant_id, id (Identifier — идентификатор объекта или записи)) | uq_pipelines_tenant_id_id |
| projects | (tenant_id, id (Identifier — идентификатор объекта или записи)) | uq_projects_tenant_id_id |
| tags | (tenant_id, id (Identifier — идентификатор объекта или записи)) | uq_tags_tenant_id_id |

Не создавать повторные ключи для tasks и memberships. UUID (Universally Unique Identifier — универсальный уникальный идентификатор) id (Identifier — идентификатор объекта или записи) остаётся первичным ключом; составной UNIQUE нужен не вместо PK (Primary Key — первичный ключ), а как допустимая цель для составного FK (Foreign Key — внешний ключ, связывающий записи таблиц).

Перед созданием проверить дубли `GROUP BY tenant_id,id HAVING count(*) > 1` для каждой таблицы. При текущей схеме с глобальным PK (Primary Key — первичный ключ) такие дубли структурно невозможны, но проверка остаётся частью preflight.

## 4. Назначения сотрудников через Membership, этап B

Целевой принцип: колонка с user UUID (Universally Unique Identifier — универсальный уникальный идентификатор) сохраняет своё имя для совместимости API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами), но составной FK (Foreign Key — внешний ключ, связывающий записи таблиц) связывает пару `(tenant_id,user_id)` с `memberships(tenant_id,user_id)`.

| Дочерняя таблица | Колонки FK (Foreign Key — внешний ключ, связывающий записи таблиц) | Родитель | Nullable | Целевое ON DELETE | Имя |
|---|---|---|---:|---|---|
| deals | (tenant_id, owner_id) | memberships(tenant_id,user_id) | да | RESTRICT | fk_deals_owner_membership_tenant_user |
| tasks | (tenant_id, owner_id) | memberships(tenant_id,user_id) | да | RESTRICT | fk_tasks_owner_membership_tenant_user |
| deal_participants | (tenant_id, user_id) | memberships(tenant_id,user_id) | нет | RESTRICT | fk_deal_participants_membership_tenant_user |
| task_participants | (tenant_id, user_id) | memberships(tenant_id,user_id) | нет | RESTRICT | fk_task_participants_membership_tenant_user |

Почему RESTRICT, а не CASCADE/SET NULL:
- CASCADE удалил бы исторические назначения;
- SET NULL не подходит для NOT NULL participant.user_id;
- для nullable owner_id автоматическое обнуление нарушило бы согласованное правило сохранения назначений;
- физическое удаление Membership должно блокироваться, пока на него ссылаются назначения.

FK (Foreign Key — внешний ключ, связывающий записи таблиц) не должен проверять `is_active = true`. Деактивация меняет только is_active и не должна нарушать FK (Foreign Key — внешний ключ, связывающий записи таблиц). Проверка активности остаётся в сервисах при создании/изменении назначения.

### 4.1 Дополнительные требования к Membership

- Сохранить `uq_memberships_tenant_user`.
- Не менять FK (Foreign Key — внешний ключ, связывающий записи таблиц) Membership → organizations/users в рамках этой миграции.
- Перед физическим удалением Membership сервис должен проверить все четыре вида назначений и связанные уведомления/историю.
- Удаление User, на которого ссылается Membership, через текущий `memberships.user_id ON DELETE CASCADE` может быть остановлено цепочкой RESTRICT от назначений. Это ожидаемый защитный эффект; сценарий удаления User должен быть отдельно определён.
- Проверить, что сервисы назначений выбирают Membership по tenant_id + user_id и требуют is_active=true только для новых/изменяемых назначений.

## 5. Tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц) CRM-связей (Customer Relationship Management — система управления взаимоотношениями с клиентами), этап C

Целевые имена используют шаблон `fk_<child>_<relation>_tenant`. Для каждой связи tenant_id входит в обе стороны FK (Foreign Key — внешний ключ, связывающий записи таблиц). Колонки tenant_id не nullable, поэтому действие SET NULL ко всей паре недопустимо: оно попыталось бы обнулить tenant_id.

| Дочерняя таблица | Колонки дочернего FK (Foreign Key — внешний ключ, связывающий записи таблиц) | Родительский ключ | Nullable | Целевое действие |
|---|---|---|---:|---|
| contact_company_links | (tenant_id, company_id) | companies(tenant_id,id (Identifier — идентификатор объекта или записи)) | нет | CASCADE |
| contact_company_links | (tenant_id, contact_id) | contacts(tenant_id,id (Identifier — идентификатор объекта или записи)) | нет | CASCADE |
| leads | (tenant_id, company_id) | companies(tenant_id,id (Identifier — идентификатор объекта или записи)) | да | SET NULL только company_id; см. примечание |
| leads | (tenant_id, contact_id) | contacts(tenant_id,id (Identifier — идентификатор объекта или записи)) | да | SET NULL только contact_id; см. примечание |
| pipeline_stages | (tenant_id, pipeline_id) | pipelines(tenant_id,id (Identifier — идентификатор объекта или записи)) | нет | CASCADE |
| deals | (tenant_id, stage_id) | pipeline_stages(tenant_id,id (Identifier — идентификатор объекта или записи)) | нет | RESTRICT |
| deals | (tenant_id, company_id) | companies(tenant_id,id (Identifier — идентификатор объекта или записи)) | да | SET NULL только company_id; см. примечание |
| deals | (tenant_id, contact_id) | contacts(tenant_id,id (Identifier — идентификатор объекта или записи)) | да | SET NULL только contact_id; см. примечание |
| deals | (tenant_id, lead_id) | leads(tenant_id,id (Identifier — идентификатор объекта или записи)) | да | SET NULL только lead_id; см. примечание |
| deal_participants | (tenant_id, deal_id) | deals(tenant_id,id (Identifier — идентификатор объекта или записи)) | нет | CASCADE |
| tasks | (tenant_id, deal_id) | deals(tenant_id,id (Identifier — идентификатор объекта или записи)) | да | SET NULL только deal_id; см. примечание |
| tasks | (tenant_id, project_id) | projects(tenant_id,id (Identifier — идентификатор объекта или записи)) | да | SET NULL только project_id; см. примечание |
| tasks | (tenant_id, company_id) | companies(tenant_id,id (Identifier — идентификатор объекта или записи)) | да | SET NULL только company_id; см. примечание |
| tasks | (tenant_id, contact_id) | contacts(tenant_id,id (Identifier — идентификатор объекта или записи)) | да | SET NULL только contact_id; см. примечание |
| tasks | (tenant_id, lead_id) | leads(tenant_id,id (Identifier — идентификатор объекта или записи)) | да | SET NULL только lead_id; см. примечание |
| task_tags | (tenant_id, task_id) | tasks(tenant_id,id (Identifier — идентификатор объекта или записи)) | нет | CASCADE |
| task_tags | (tenant_id, tag_id) | tags(tenant_id,id (Identifier — идентификатор объекта или записи)) | нет | CASCADE |
| task_participants | (tenant_id, task_id) | tasks(tenant_id,id (Identifier — идентификатор объекта или записи)) | нет | CASCADE |

Для FK (Foreign Key — внешний ключ, связывающий записи таблиц) с nullable target PostgreSQL должен обнулять только целевую колонку, оставляя tenant_id. В PostgreSQL это возможно через column-list в действии `ON DELETE SET NULL (target_column)` для поддерживаемых версий сервера. До фиксации миграции проверить фактическую версию PostgreSQL и поддержку синтаксиса. Если версия не поддерживает column-list, использовать альтернативу: RESTRICT FK (Foreign Key — внешний ключ, связывающий записи таблиц) и явное обнуление ссылки в доменном сервисе в той же транзакции перед удалением родителя. Не применять обычный составной `ON DELETE SET NULL` ко всей паре.

Для `task_participants.task_id` составной FK (Foreign Key — внешний ключ, связывающий записи таблиц) уже присутствует в модели и имеет имя `fk_task_participants_tenant_task`; миграция должна сверить реальную БД и не создавать дубликат. Его нужно сохранить.

### 5.1 Примечание по именам и индексам

Имена новых ограничений:
- `fk_contact_company_links_company_tenant`
- `fk_contact_company_links_contact_tenant`
- `fk_leads_company_tenant`
- `fk_leads_contact_tenant`
- `fk_pipeline_stages_pipeline_tenant`
- `fk_deals_stage_tenant`
- `fk_deals_company_tenant`
- `fk_deals_contact_tenant`
- `fk_deals_lead_tenant`
- `fk_deal_participants_deal_tenant`
- `fk_tasks_deal_tenant`
- `fk_tasks_project_tenant`
- `fk_tasks_company_tenant`
- `fk_tasks_contact_tenant`
- `fk_tasks_lead_tenant`
- `fk_task_tags_task_tenant`
- `fk_task_tags_tag_tenant`

Перед созданием проверить индексы на дочерних FK-колонках (Foreign Key — внешний ключ, связывающий записи таблиц). Существующие индексы с tenant_id + target_id в большинстве перечисленных таблиц уже присутствуют; не создавать дублирующие индексы без проверки плана запросов.

## 6. История активностей и комментариев — отдельный этап D (блокирующий)

Не включать Activity и Comment в обычную миграцию tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц) до реализации стратегии snapshot.

### 6.1 Текущее состояние и конфликт

- Activity target FK (Foreign Key — внешний ключ, связывающий записи таблиц) сейчас `ON DELETE SET NULL`, но модель не содержит snapshot-названия связанной сущности.
- Comment target FK (Foreign Key — внешний ключ, связывающий записи таблиц) сейчас `ON DELETE CASCADE`; физическое удаление сущности уничтожает комментарий.
- Comment имеет CHECK `ck_comments_single_target`: ровно одна из deal_id/company_id/contact_id/lead_id должна быть NOT NULL.
- Поэтому простое обнуление target_id у Comment нарушит CHECK.
- Существующий тест `backend/tests/test_activities.py::test_comments_lifecycle` ожидает каскадное удаление комментария и должен быть изменён в рамках реализации согласованного поведения.

### 6.2 Предлагаемая модель сохранения

Добавить в обе таблицы snapshot-поля:
- `target_type` — тип исходной сущности: deal/company/contact/lead;
- `target_name` — название/имя сущности на момент отвязки.

Точные типы/длины и отображаемый fallback должны быть закреплены в реализации после проверки схем DTO (Data Transfer Object — структура передачи данных между компонентами)/UI (User Interface — пользовательский интерфейс). Для Comment CHECK заменить на правило: допустим ровно один активный target FK (Foreign Key — внешний ключ, связывающий записи таблиц) либо snapshot-only запись с target_type + target_name. Для Activity допускается отсутствие активных target FK (Foreign Key — внешний ключ, связывающий записи таблиц) при наличии snapshot.

Удаление сущности должно выполняться доменной операцией в одной транзакции:
1. найти связанные Activity и Comment по tenant_id;
2. записать target_type и target_name до удаления сущности;
3. обнулить только соответствующий target_id;
4. удалить сущность;
5. зафиксировать транзакцию.

Для таких target FK (Foreign Key — внешний ключ, связывающий записи таблиц) после миграции использовать составные tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц) с RESTRICT/NO ACTION, чтобы БД не обнуляла ссылки без snapshot. Snapshot-операция выполняется приложением до DELETE. Это предотвращает обход логики через обычный каскад и обеспечивает сохранность текста и названия.

Для Activity/Comment нужны отдельные составные FK (Foreign Key — внешний ключ, связывающий записи таблиц):
- (tenant_id, deal_id) → deals(tenant_id,id (Identifier — идентификатор объекта или записи));
- (tenant_id, company_id) → companies(tenant_id,id (Identifier — идентификатор объекта или записи));
- (tenant_id, contact_id) → contacts(tenant_id,id (Identifier — идентификатор объекта или записи));
- (tenant_id, lead_id) → leads(tenant_id,id (Identifier — идентификатор объекта или записи)).

Имена по шаблону `fk_<table>_<target>_tenant`. В миграции следует явно удалить старые FK (Foreign Key — внешний ключ, связывающий записи таблиц) после проверки их реальных имён и создать новые. Все target_id nullable.

### 6.3 Вопрос, требующий решения перед реализацией

Снимок названия должен сохранять именно название на момент удаления, а не актуальное название (его уже не существует). Для сущности без названия использовать стабильный человекочитаемый fallback. Нужен также выбор формата `target_type`: VARCHAR с CHECK или PostgreSQL enum. Предпочтителен VARCHAR + CHECK для простоты последующих расширений.

## 7. Последовательность миграций

Рекомендуемая последовательность — отдельные миграции, не одна большая:

1. **0019_tenant_composite_unique_keys** — восемь UNIQUE по (tenant_id,id (Identifier — идентификатор объекта или записи)).
2. **0020_membership_assignment_foreign_keys** — четыре назначения на Membership. Перед миграцией выполнить preflight и убедиться, что Membership существует для каждой пары tenant/user.
3. **0021_tenant_aware_crm_foreign_keys** — связи из раздела 5, исключая Activity/Comment. Учитывать поддержку column-list SET NULL или применить сервисную альтернативу.
4. **0022_history_target_snapshots** — поля snapshot, изменение CHECK Comment, tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц) для Activity/Comment с RESTRICT; порядок backfill/constraint должен соответствовать действующим данным.
5. Отдельный этап изменения сервисов/тестов для snapshot-before-delete, запрета удаления Membership с назначениями, проверок активности новых назначений и обновления уведомления о назначениях. Это не миграция БД и требует отдельного подтверждения.

Номера 0019–0022 предварительные: перед созданием проверить, что ветка миграций по-прежнему заканчивается на `0018_task_templates`.

## 8. Обязательные preflight-проверки перед каждой миграцией

### 8.1 Каталог существующих FK (Foreign Key — внешний ключ, связывающий записи таблиц) и их имена

Получить из `pg_constraint`:
- schema/table;
- constraint name;
- constraint type;
- ordered source columns;
- referenced table/columns;
- delete action;
- validation status.

Нельзя строить DROP CONSTRAINT на предположениях вида `<table>_<column>_fkey`. В миграции использовать имена, реально возвращённые каталогом, и сверять их с ожидаемой картой.

### 8.2 Данные

Повторить на целевой базе:
- все пары назначения (deals.owner_id, tasks.owner_id, deal_participants.user_id, task_participants.user_id) имеют Membership в том же tenant;
- все target_id во всех перечисленных таблицах указывают на родителя с тем же tenant_id;
- все пары pipeline_stages.pipeline_id и deals.stage_id согласованы по tenant;
- все пары task_tags и participant associations согласованы;
- нет Comment с нулём/несколькими target;
- snapshot-поля для существующих Activity/Comment заполняются корректно до отвязки;
- количество затрагиваемых строк и размер таблиц.

Preflight от 27.12.2026 для локальной базы показал ноль найденных нарушений, но в ней было 0 activities и 0 comments. Это не подтверждает корректность backfill истории на наполненной базе и не является проверкой production.

### 8.3 Версия PostgreSQL и блокировки

- Зафиксировать `server_version_num`.
- Проверить поддержку `ON DELETE SET NULL (column_list)`.
- Оценить размер таблиц и ожидаемую длительность блокировок.
- Уникальные ограничения создаются обычным способом или через отдельный unique index concurrently с последующим attach constraint, если объём данных/доступность требуют снижения блокировок. `NOT VALID` для UNIQUE не существует.
- Для FK (Foreign Key — внешний ключ, связывающий записи таблиц) на крупных таблицах рассмотреть `ADD CONSTRAINT ... NOT VALID`, затем отдельный `VALIDATE CONSTRAINT`. Это не отменяет предварительную проверку данных и требует корректного управления транзакциями Alembic.
- Согласовать окно обслуживания, таймауты блокировок и мониторинг долгих транзакций.

## 9. Тестовая матрица

| Сценарий | Ожидаемый результат |
|---|---|
| FK (Foreign Key — внешний ключ, связывающий записи таблиц) на родителя того же tenant | Успех |
| FK (Foreign Key — внешний ключ, связывающий записи таблиц) на родителя другого tenant | Ошибка PostgreSQL |
| Назначение на Membership того же tenant | Успех |
| Назначение на пользователя без Membership в tenant | Ошибка PostgreSQL |
| Деактивация Membership при существующих назначениях | Успех, назначения остаются |
| Создание нового назначения на неактивное Membership через сервис | Отказ сервиса |
| Удаление Membership при существующих назначениях | RESTRICT |
| Удаление Membership после ручной обработки назначений | Допускается по отдельной политике |
| Удаление компании/контакта/лида/сделки с историей | История остаётся, target_id NULL, snapshot заполнен |
| Отображение истории после удаления сущности | Обычный текст без ссылки |
| Удаление задачи | TaskTag и TaskParticipant удаляются каскадно |
| Удаление воронки с этапами без сделок | Этапы удаляются каскадно |
| Удаление этапа, на который ссылается сделка | RESTRICT |

Нужны DB-level (Database — база данных) тесты на прямую вставку cross-tenant FK (Foreign Key — внешний ключ, связывающий записи таблиц), а не только API-тесты (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) с несуществующим UUID (Universally Unique Identifier — универсальный уникальный идентификатор). Для всех типов связей должны быть реальные записи двух разных организаций.

## 10. Известные риски и открытые вопросы

1. **PostgreSQL version / SET NULL column-list.** До окончательного DDL (Data Definition Language — язык определения структуры данных) подтвердить версию сервера. Иначе использовать RESTRICT + явное снятие ссылки в сервисе.
2. **Удаление User.** Текущий Membership.user_id CASCADE в сочетании с RESTRICT назначений блокирует удаление пользователя при неразобранных назначениях. Это соответствует запрету потери назначений, но UX (User Experience — пользовательский опыт и удобство работы с системой)/операция удаления User должна быть описана отдельно.
3. **Удаление Organization.** TenantEntityMixin и Membership ссылаются на Organization с CASCADE. Удаление всей организации удалит и её данные; политика удаления/архивации организации находится вне текущего объёма и должна быть подтверждена отдельно.
4. **История.** В локальной базе на дату preflight Activity и Comment пусты; backfill на реальных исторических данных пока не проверен.
5. **ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных).** После изменения миграций нужно синхронно обновить ForeignKeyConstraint в моделях. Для составных FK (Foreign Key — внешний ключ, связывающий записи таблиц) SQLAlchemy relationship может потребовать явного primaryjoin/foreign_keys, иначе ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) может неоднозначно сопоставить tenant_id.
6. **Сервисы и JOIN.** Составной FK (Foreign Key — внешний ключ, связывающий записи таблиц) обеспечивает целостность записи, но запросы должны сохранять tenant-фильтрацию и использовать tenant-aware join по обеим колонкам там, где это необходимо.
7. **Существующие FK (Foreign Key — внешний ключ, связывающий записи таблиц) имена.** Имена из локального PostgreSQL catalog зафиксированы в разделе 12.3. Перед написанием и запуском миграций обязательно повторить сверку на целевой БД; локальные имена нельзя автоматически считать идентичными production.
8. **Миграции и код — единый релизный контракт.** Нельзя выкатывать tenant-aware ограничения отдельно от совместимого ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) и сервисной логики.

## 11. Итоговое решение

Технически безопасный путь: сначала добавить составные ключи, затем перевести назначения на Membership, затем обычные CRM-связи (Customer Relationship Management — система управления взаимоотношениями с клиентами), и только после согласования snapshot-модели — Activity/Comment. Деактивация Membership не затрагивает FK (Foreign Key — внешний ключ, связывающий записи таблиц), а физическое удаление членства блокируется при наличии ссылок.

**На этом этапе ничего не реализовано.** Документ фиксирует карту целевых связей и последовательность. Локальные имена FK (Foreign Key — внешний ключ, связывающий записи таблиц) и версия PostgreSQL проверены и зафиксированы в разделе 12; перед миграциями необходим повторный preflight целевого окружения и отдельное согласование snapshot-полей.


## 12. Дополнение после проверки PostgreSQL catalog (27.12.2026)

Проверка выполнена на локальной БД `crystal_crm` в схеме `public`. Соединение переведено в `BEGIN READ ONLY`; после чтения каталога выполнен `ROLLBACK`. DDL (Data Definition Language — язык определения структуры данных)/DML (Data Manipulation Language — язык манипулирования данными) не выполнялись.

### 12.1 Версия PostgreSQL

- `server_version = 18.7`
- `server_version_num = 180007`

PostgreSQL 18 поддерживает column-list для `ON DELETE SET NULL (target_column)`. Следовательно, для nullable CRM-ссылок (Customer Relationship Management — система управления взаимоотношениями с клиентами) можно сохранить `tenant_id` и обнулять только nullable target_id. Это снимает ранее отмеченный version blocker для локальной среды. Перед production rollout версию production-сервера всё равно нужно проверить отдельно.

### 12.2 Обнаруженное упущение: DealTransition

В первоначальную карту связей не были включены три ссылки таблицы `deal_transitions`. Это отдельная tenant-owned история переходов сделки, поэтому её также необходимо защитить:

| Дочерняя таблица | Колонки | Родитель | Nullable | Целевое действие | Имя нового FK (Foreign Key — внешний ключ, связывающий записи таблиц) |
|---|---|---|---:|---|---|
| deal_transitions | (tenant_id, deal_id) | deals(tenant_id,id (Identifier — идентификатор объекта или записи)) | нет | CASCADE | fk_deal_transitions_deal_tenant |
| deal_transitions | (tenant_id, from_stage_id) | pipeline_stages(tenant_id,id (Identifier — идентификатор объекта или записи)) | да | SET NULL (from_stage_id) | fk_deal_transitions_from_stage_tenant |
| deal_transitions | (tenant_id, to_stage_id) | pipeline_stages(tenant_id,id (Identifier — идентификатор объекта или записи)) | да | SET NULL (to_stage_id) | fk_deal_transitions_to_stage_tenant |

Снимки `from_stage_name`, `to_stage_name` и `actor_name` уже предусмотрены моделью DealTransition. При удалении этапа допускается обнулить только stage_id, сохранив tenant_id и snapshot названия. Ссылку `deal_id` удаление сделки каскадно удаляет вместе с её историей переходов — это соответствует текущей модели истории сделки, которая не является самостоятельной историей после удаления самой сделки. Это отличается от согласованного правила для Activity и Comment.

Итого к разделу 5 добавляются три связи. Число обычных CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц) из первоначального перечня увеличивается с 18 до 21, не считая Activity/Comment и четырёх Membership assignment FK (Foreign Key — внешний ключ, связывающий записи таблиц).

### 12.3 Фактические имена существующих FK (Foreign Key — внешний ключ, связывающий записи таблиц) в PostgreSQL

Ниже — имена, которые реально вернул `pg_constraint`. В будущих миграциях удалять именно эти ограничения, если они ещё существуют на момент upgrade.

| Таблица | Существующий FK (Foreign Key — внешний ключ, связывающий записи таблиц) | Текущая ссылка |
|---|---|---|
| contact_company_links | fk_contact_company_links_company_id_companies | company_id → companies.id (Identifier — идентификатор объекта или записи) CASCADE |
| contact_company_links | fk_contact_company_links_contact_id_contacts | contact_id → contacts.id (Identifier — идентификатор объекта или записи) CASCADE |
| leads | fk_leads_company_id_companies | company_id → companies.id (Identifier — идентификатор объекта или записи) SET NULL |
| leads | fk_leads_contact_id_contacts | contact_id → contacts.id (Identifier — идентификатор объекта или записи) SET NULL |
| pipeline_stages | fk_pipeline_stages_pipeline_id_pipelines | pipeline_id → pipelines.id (Identifier — идентификатор объекта или записи) CASCADE |
| deals | fk_deals_stage_id_pipeline_stages | stage_id → pipeline_stages.id (Identifier — идентификатор объекта или записи) RESTRICT |
| deals | fk_deals_company_id_companies | company_id → companies.id (Identifier — идентификатор объекта или записи) SET NULL |
| deals | fk_deals_contact_id_contacts | contact_id → contacts.id (Identifier — идентификатор объекта или записи) SET NULL |
| deals | fk_deals_lead_id_leads | lead_id → leads.id (Identifier — идентификатор объекта или записи) SET NULL |
| deals | fk_deals_owner_id_users | owner_id → users.id (Identifier — идентификатор объекта или записи) SET NULL |
| deal_participants | fk_deal_participants_deal_id_deals | deal_id → deals.id (Identifier — идентификатор объекта или записи) CASCADE |
| deal_participants | fk_deal_participants_user_id_users | user_id → users.id (Identifier — идентификатор объекта или записи) CASCADE |
| tasks | fk_tasks_owner_id_users | owner_id → users.id (Identifier — идентификатор объекта или записи) SET NULL |
| tasks | fk_tasks_deal_id_deals | deal_id → deals.id (Identifier — идентификатор объекта или записи) SET NULL |
| tasks | fk_tasks_project_id_projects | project_id → projects.id (Identifier — идентификатор объекта или записи) SET NULL |
| tasks | fk_tasks_company_id_companies | company_id → companies.id (Identifier — идентификатор объекта или записи) SET NULL |
| tasks | fk_tasks_contact_id_contacts | contact_id → contacts.id (Identifier — идентификатор объекта или записи) SET NULL |
| tasks | fk_tasks_lead_id_leads | lead_id → leads.id (Identifier — идентификатор объекта или записи) SET NULL |
| task_tags | fk_task_tags_task_id_tasks | task_id → tasks.id (Identifier — идентификатор объекта или записи) CASCADE |
| task_tags | fk_task_tags_tag_id_tags | tag_id → tags.id (Identifier — идентификатор объекта или записи) CASCADE |
| task_participants | fk_task_participants_tenant_task | (tenant_id,task_id) → tasks(tenant_id,id (Identifier — идентификатор объекта или записи)) CASCADE; оставить |
| task_participants | fk_task_participants_user_id_users | user_id → users.id (Identifier — идентификатор объекта или записи) CASCADE |
| deal_transitions | fk_deal_transitions_deal_id_deals | deal_id → deals.id (Identifier — идентификатор объекта или записи) CASCADE |
| deal_transitions | fk_deal_transitions_from_stage_id_pipeline_stages | from_stage_id → pipeline_stages.id (Identifier — идентификатор объекта или записи) SET NULL |
| deal_transitions | fk_deal_transitions_to_stage_id_pipeline_stages | to_stage_id → pipeline_stages.id (Identifier — идентификатор объекта или записи) SET NULL |
| activities | fk_activities_deal_id_deals | deal_id → deals.id (Identifier — идентификатор объекта или записи) SET NULL |
| activities | fk_activities_company_id_companies | company_id → companies.id (Identifier — идентификатор объекта или записи) SET NULL |
| activities | fk_activities_contact_id_contacts | contact_id → contacts.id (Identifier — идентификатор объекта или записи) SET NULL |
| activities | fk_activities_lead_id_leads | lead_id → leads.id (Identifier — идентификатор объекта или записи) SET NULL |
| comments | fk_comments_deal_id_deals | deal_id → deals.id (Identifier — идентификатор объекта или записи) CASCADE |
| comments | fk_comments_company_id_companies | company_id → companies.id (Identifier — идентификатор объекта или записи) CASCADE |
| comments | fk_comments_contact_id_contacts | contact_id → contacts.id (Identifier — идентификатор объекта или записи) CASCADE |
| comments | fk_comments_lead_id_leads | lead_id → leads.id (Identifier — идентификатор объекта или записи) CASCADE |

Служебные FK (Foreign Key — внешний ключ, связывающий записи таблиц) на `tenant_id → organizations.id`, `author_id/actor_id/creator_id → users.id` не включены в таблицу замены tenant-to-tenant связей. Они не являются ссылками на CRM-родительские (Customer Relationship Management — система управления взаимоотношениями с клиентами) сущности или назначениями сотрудников. Для авторства/создателя требуется отдельная политика сохранения атрибуции; не переводить их автоматически на Membership в рамках этой миграции.

### 12.4 Дополнительная связь Task creator

У таблицы tasks существует `creator_id → users.id ON DELETE SET NULL` (`fk_tasks_creator_id_users`). Это поле фиксирует создателя, а не текущего ответственного/участника. В текущую Membership assignment migration оно не включается. Перед отдельной работой с удалением пользователей следует проверить наличие creator snapshot и определить, должна ли атрибуция создателя сохраняться аналогично author_name в Activity/Comment.

### 12.5 Что теперь известно о реальных именах

Проверка каталога подтвердила стандартный шаблон имён FK (Foreign Key — внешний ключ, связывающий записи таблиц), используемый текущей БД, например `fk_deals_owner_id_users`, `fk_tasks_owner_id_users`, `fk_task_participants_tenant_task`. Все FK (Foreign Key — внешний ключ, связывающий записи таблиц), которые перечислены в таблице 12.3, на момент проверки были `convalidated = true`.

Наличие FK (Foreign Key — внешний ключ, связывающий записи таблиц) на таблице task_participants уже подтверждено и должно быть сохранено, а не пересоздано. Участники сделок пока защищены только отдельными FK (Foreign Key — внешний ключ, связывающий записи таблиц) deal_id → deals.id (Identifier — идентификатор объекта или записи) и user_id → users.id (Identifier — идентификатор объекта или записи); составной tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц) отсутствует.

### 12.6 Временный диагностический скрипт

Для чтения catalog использовался временный файл:
`backend\_readonly_fk_catalog_check.py`.

После завершения проверки временный скрипт удалён. Он не является частью приложения или миграций.


## 13. Финальная проверка полноты карты связей (27.12.2026)

Проверка выполнена после повторного обхода backend-моделей через Graphify и прямого сопоставления ORM-объявлений (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) с каталогом PostgreSQL. В файловом обходе анализировались только Python-файлы backend; `node_modules` и Vite не затрагивались. Каталог БД читался в транзакции `BEGIN READ ONLY` с последующим `ROLLBACK`. Временный диагностический скрипт удалён. Исходный код, миграции и данные не изменялись.

### 13.1 Полный перечень таблиц с tenant_id

В локальной схеме public обнаружено 19 таблиц с колонкой `tenant_id`:

| Таблица | Модель / происхождение tenant_id | Классификация |
|---|---|---|
| activities | Activity, TenantEntityMixin | Tenant-owned CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) history |
| comments | Comment, TenantEntityMixin | Tenant-owned CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) history |
| companies | Company, TenantEntityMixin | Tenant-owned CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) entity |
| contact_company_links | ContactCompanyLink, TenantEntityMixin | Tenant-owned association |
| contacts | Contact, TenantEntityMixin | Tenant-owned CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) entity |
| deal_participants | DealParticipant, TenantEntityMixin | Tenant-owned assignment association |
| deal_transitions | DealTransition, TenantEntityMixin | Tenant-owned deal history |
| deals | Deal, TenantEntityMixin | Tenant-owned CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) entity |
| leads | Lead, TenantEntityMixin | Tenant-owned CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) entity |
| memberships | Membership, отдельная модель | Членство пользователя в организации |
| pipeline_stages | PipelineStage, TenantEntityMixin | Tenant-owned child entity |
| pipelines | Pipeline, TenantEntityMixin | Tenant-owned CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) entity |
| projects | Project, TenantEntityMixin | Tenant-owned task entity |
| tags | Tag, TenantEntityMixin | Tenant-owned dictionary |
| task_participants | TaskParticipant, TenantEntityMixin | Tenant-owned assignment association |
| task_tags | TaskTag, TenantEntityMixin | Tenant-owned association |
| task_templates | TaskTemplate, TenantEntityMixin | Tenant-owned template |
| tasks | Task, TenantEntityMixin | Tenant-owned CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) entity |
| audit_log | AuditLog, отдельная модель | Глобальный журнал с необязательным tenant context |

Все 17 моделей, использующих TenantEntityMixin, получают обязательный FK (Foreign Key — внешний ключ, связывающий записи таблиц) `tenant_id → organizations.id ON DELETE CASCADE`. Membership имеет такой же обязательный FK (Foreign Key — внешний ключ, связывающий записи таблиц), но не наследует TenantEntityMixin. AuditLog отличается: `tenant_id` nullable и ссылается на Organization через `ON DELETE SET NULL`; это контекст аудита, а не tenant-owned сущность с обязательной принадлежностью.

Дополнительные таблицы без tenant_id:
- `organizations` — корневая сущность организации;
- `users` — глобальная учётная запись;
- `auth_sessions` — глобальная сессия пользователя;
- `alembic_version` — служебная таблица Alembic.

### 13.2 Проверка ранее не охваченных таблиц

**task_templates**
- Модель: `backend/app/modules/tasks/models.py`, `TaskTemplate`.
- Содержит tenant_id через TenantEntityMixin, собственные UNIQUE `(tenant_id,name)` и FK (Foreign Key — внешний ключ, связывающий записи таблиц) tenant_id → organizations.
- Не содержит FK (Foreign Key — внешний ключ, связывающий записи таблиц) на Task, User, Membership или другую CRM-сущность (Customer Relationship Management — система управления взаимоотношениями с клиентами).
- Вывод: отдельный tenant-aware межтабличный FK (Foreign Key — внешний ключ, связывающий записи таблиц) не требуется; таблица уже изолирована обязательным tenant_id. UNIQUE `(tenant_id,id)` для неё не нужен, пока на неё не ссылаются составные FK (Foreign Key — внешний ключ, связывающий записи таблиц).

**audit_log**
- Модель: `backend/app/modules/audit/models.py`, `AuditLog`.
- FK (Foreign Key — внешний ключ, связывающий записи таблиц): `tenant_id → organizations.id ON DELETE SET NULL`, nullable; `actor_id → users.id ON DELETE SET NULL`, nullable.
- Это журнал с необязательным контекстом организации. actor_id — атрибуция автора события, не назначение сотрудника.
- Вывод: не включать в Membership assignment FK (Foreign Key — внешний ключ, связывающий записи таблиц) и не переводить tenant_id на composite FK (Foreign Key — внешний ключ, связывающий записи таблиц). При удалении организации текущая модель сохраняет запись аудита, снимая tenant context. Это поведение следует сохранить, если отдельной политикой аудита не будет установлено иное.

**auth_sessions и users**
- `users` — глобальная учётная запись, tenant_id отсутствует.
- `auth_sessions` — глобальная сессия, содержит только FK (Foreign Key — внешний ключ, связывающий записи таблиц) `user_id → users.id ON DELETE CASCADE`; tenant_id отсутствует.
- Вывод: не являются tenant-owned CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) таблицами; composite tenant FK (Foreign Key — внешний ключ, связывающий записи таблиц) не применим. Удаление User отзывает/удаляет его сессии, что соответствует текущей модели.

**memberships**
- Имеет UNIQUE `(tenant_id,user_id)` и два обычных FK (Foreign Key — внешний ключ, связывающий записи таблиц): tenant_id → organizations, user_id → users.
- Уже существующий UNIQUE является целевым ключом для четырёх назначений, перечисленных в разделе 4. Отдельный UNIQUE `(tenant_id,id)` не нужен.

### 13.3 Полнота карты межтабличных связей

Сопоставление моделей и PostgreSQL catalog подтверждает следующий состав:

1. **21 обычная CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) tenant-aware связь** из раздела 5, включая три связи DealTransition из раздела 12.2.
2. **4 назначения Membership** из раздела 4: Deal.owner, Task.owner, DealParticipant.user и TaskParticipant.user.
3. **8 target-связей Activity/Comment** (по четыре на каждую модель) — отдельный этап snapshot из раздела 6.
4. **1 существующий composite FK** (Foreign Key — внешний ключ, связывающий записи таблиц) `task_participants(tenant_id,task_id) → tasks(tenant_id,id)`; сохранить без дублирования.
5. **Tenant root FK** (Foreign Key — внешний ключ, связывающий записи таблиц) от tenant-owned таблиц к organizations — обязательный базовый FK (Foreign Key — внешний ключ, связывающий записи таблиц), а не связь между CRM-сущностями (Customer Relationship Management — система управления взаимоотношениями с клиентами).
6. **Global identity/attribution FK** (Foreign Key — внешний ключ, связывающий записи таблиц) на users: AuthSession.user_id, Membership.user_id, Deal/Task owner и participant user_id, Task.creator_id, Activity/Comment author_id, DealTransition.actor_id, AuditLog.actor_id. Из них только четыре поля назначения переводятся на Membership. Creator/author/actor остаются отдельной политикой атрибуции.

Дополнительно проверены все FK (Foreign Key — внешний ключ, связывающий записи таблиц) в каталоге, включая служебные связи на organizations и users. Все найденные FK (Foreign Key — внешний ключ, связывающий записи таблиц) имели `convalidated = true`. В моделях backend не обнаружены декларации SQLAlchemy `relationship()`, `primaryjoin` или `secondaryjoin`; связи сейчас заданы на уровне колонок и ограничений. Следовательно, в текущих моделях нет ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) relationship-конфигураций, которые нужно дополнительно синхронизировать с составными FK (Foreign Key — внешний ключ, связывающий записи таблиц). После их будущего добавления/введения relationship это потребуется пересмотреть.

### 13.4 Подтверждённые исключения — не пропуски миграции

| Поле / связь | Почему не включается в tenant-aware CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) FK (Foreign Key — внешний ключ, связывающий записи таблиц) |
|---|---|
| `tasks.creator_id → users.id` | Создатель задачи, не исполнитель и не участник. Требует отдельной политики сохранения creator attribution. |
| `activities.author_id → users.id` | Автор активности; уже есть author_name snapshot. Не назначение. |
| `comments.author_id → users.id` | Автор комментария; уже есть author_name snapshot. Не назначение. |
| `deal_transitions.actor_id → users.id` | Автор перехода; есть actor_name snapshot. Не назначение. |
| `audit_log.actor_id → users.id` | Атрибуция действия в глобальном журнале. |
| `auth_sessions.user_id → users.id` | Глобальная связь сессии с учётной записью. |
| `memberships.user_id → users.id` | Глобальная идентичность участника; tenant scope задаётся парой Membership (tenant_id,user_id). |
| `audit_log.tenant_id → organizations.id` | Nullable контекст аудита с SET NULL, не обязательная tenant ownership. |
| `task_templates.tenant_id → organizations.id` | Шаблон не имеет ссылок на другие CRM-сущности (Customer Relationship Management — система управления взаимоотношениями с клиентами); обязательная tenant ownership уже обеспечена. |

### 13.5 Сверка ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) и PostgreSQL catalog

Каталог локальной БД содержит 22 прикладные таблицы (плюс `alembic_version`). Их состав согласуется с найденными декларациями моделей. Все FK (Foreign Key — внешний ключ, связывающий записи таблиц), перечисленные в каталоге, валидированы. Проверка подтвердила:
- `task_participants` уже имеет composite FK (Foreign Key — внешний ключ, связывающий записи таблиц) на tasks;
- `deal_participants` такого FK (Foreign Key — внешний ключ, связывающий записи таблиц) пока не имеет;
- `task_tags` пока имеет два отдельных FK (Foreign Key — внешний ключ, связывающий записи таблиц) на tasks и tags;
- `deal_transitions` содержит три обычных FK (Foreign Key — внешний ключ, связывающий записи таблиц) на deals/pipeline_stages;
- `audit_log` имеет два nullable FK (Foreign Key — внешний ключ, связывающий записи таблиц) на organizations/users;
- `task_templates` не содержит дополнительных FK (Foreign Key — внешний ключ, связывающий записи таблиц) кроме tenant_id из TenantEntityMixin.

В разделах 2, 4, 5, 6 и 12 следует руководствоваться фактическим составом связей, зафиксированным здесь и в предыдущих дополнениях. В частности, отсутствие task_templates в таблицах межтабличных связей является ожидаемым, а не пропуском.

### 13.6 Итог финальной проверки

Карта межтабличных связей для текущего набора backend-моделей и локальной схемы PostgreSQL полна в пределах проверенного состояния репозитория и БД. Новых CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) target-связей, требующих добавления в миграции 0019–0022, кроме уже внесённых DealTransition, не обнаружено.

Остаются отдельные вопросы проектирования, не являющиеся пропущенными FK (Foreign Key — внешний ключ, связывающий записи таблиц):
- политика сохранения creator attribution для Task.creator_id;
- политика удаления/архивации Organization и глобальной User;
- production-версия PostgreSQL и повторный preflight на целевой базе;
- отсутствие реальных строк Activity/Comment в локальной БД на момент preflight — snapshot/backfill остаётся непроверенным на наполненных данных.

**Результат:** состав миграционной карты подтверждён; исходный код, Alembic migrations и база данных не изменялись. Обновлён только этот документ.

## 14. Актуальное состояние реализации и сверка с PostgreSQL (27.12.2026)

> Этот раздел является актуальным источником истины для текущего состояния. Он уточняет и заменяет исторические формулировки в разделах 2–7 и 12–13, где миграции описывались как будущие или где фиксировалось состояние до revision 0018.

### 14.1 Фактическое состояние БД

Проверка выполнена непосредственно по локальной БД в транзакции BEGIN READ ONLY с ROLLBACK. Секреты подключения не выводились. DDL (Data Definition Language — язык определения структуры данных)/DML (Data Manipulation Language — язык манипулирования данными) и миграции в ходе этой проверки не выполнялись.

- PostgreSQL: **18.7**.
- Alembic revision: **0022_history_snapshots**.
- В public обнаружено **19 таблиц с колонкой tenant_id**: 17 tenant-owned таблиц на TenantEntityMixin, memberships и audit_log.
- audit_log.tenant_id nullable и является контекстом аудита, а не обязательной tenant ownership.
- organizations, users, auth_sessions не имеют tenant_id; alembic_version — служебная таблица.
- Все FK (Foreign Key — внешний ключ, связывающий записи таблиц), возвращённые из pg_constraint, имеют convalidated = true.

### 14.2 Составные UNIQUE в текущей БД

Составные UNIQUE (tenant_id,id (Identifier — идентификатор объекта или записи)) присутствуют у всех восьми parent-таблиц: companies, contacts, deals, leads, pipeline_stages, pipelines, projects, tags.

Дополнительно:
- tasks(tenant_id,id (Identifier — идентификатор объекта или записи)) — uq_tasks_tenant_id_id;
- memberships(tenant_id,user_id) — uq_memberships_tenant_user.

### 14.3 Membership assignment FK (Foreign Key — внешний ключ, связывающий записи таблиц) — уже реализованы

Все четыре назначения в текущем catalog ссылаются на Membership по паре (tenant_id,user_id) и имеют ON DELETE RESTRICT:

| Таблица | Текущий FK (Foreign Key — внешний ключ, связывающий записи таблиц) | Целевая пара |
|---|---|---|
| deals | fk_deals_owner_membership | (tenant_id, owner_id) → memberships(tenant_id, user_id) |
| tasks | fk_tasks_owner_membership | (tenant_id, owner_id) → memberships(tenant_id, user_id) |
| deal_participants | fk_deal_participants_membership | (tenant_id, user_id) → memberships(tenant_id, user_id) |
| task_participants | fk_task_participants_membership | (tenant_id, user_id) → memberships(tenant_id, user_id) |

Деактивация Membership не нарушает эти FK (Foreign Key — внешний ключ, связывающий записи таблиц): условие is_active в ограничение не включено. Физическое удаление членства блокируется, пока на него ссылаются назначения.

### 14.4 CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц) — уже реализованы

Фактические связи в PostgreSQL:

| Таблица | Составной FK (Foreign Key — внешний ключ, связывающий записи таблиц) | Действие |
|---|---|---|
| contact_company_links | fk_contact_company_links_company_tenant → companies | CASCADE |
| contact_company_links | fk_contact_company_links_contact_tenant → contacts | CASCADE |
| leads | fk_leads_company_tenant → companies | SET NULL (company_id) |
| leads | fk_leads_contact_tenant → contacts | SET NULL (contact_id) |
| pipeline_stages | fk_pipeline_stages_pipeline_tenant → pipelines | CASCADE |
| deals | fk_deals_stage_tenant → pipeline_stages | RESTRICT |
| deals | fk_deals_company_tenant → companies | SET NULL (company_id) |
| deals | fk_deals_contact_tenant → contacts | SET NULL (contact_id) |
| deals | fk_deals_lead_tenant → leads | SET NULL (lead_id) |
| deal_participants | fk_deal_participants_deal_tenant → deals | CASCADE |
| tasks | fk_tasks_deal_tenant → deals | SET NULL (deal_id) |
| tasks | fk_tasks_project_tenant → projects | SET NULL (project_id) |
| tasks | fk_tasks_company_tenant → companies | SET NULL (company_id) |
| tasks | fk_tasks_contact_tenant → contacts | SET NULL (contact_id) |
| tasks | fk_tasks_lead_tenant → leads | SET NULL (lead_id) |
| task_tags | fk_task_tags_task_tenant → tasks | CASCADE |
| task_tags | fk_task_tags_tag_tenant → tags | CASCADE |
| deal_transitions | fk_deal_transitions_deal_tenant → deals | CASCADE |
| deal_transitions | fk_deal_transitions_from_stage_tenant → pipeline_stages | SET NULL (from_stage_id) |
| deal_transitions | fk_deal_transitions_to_stage_tenant → pipeline_stages | SET NULL (to_stage_id) |
| task_participants | fk_task_participants_tenant_task → tasks | CASCADE; существующий FK (Foreign Key — внешний ключ, связывающий записи таблиц) сохранён |

Это 21 обычная CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) tenant-aware связь, включая уже существующий составной FK (Foreign Key — внешний ключ, связывающий записи таблиц) task_participants → tasks. В сумме 20 связей созданы/заменены миграцией 0021, одна существовала до неё и сохранена.

### 14.5 Activity и Comment — snapshot-стратегия уже реализована

В обеих таблицах присутствуют четыре составных target FK (Foreign Key — внешний ключ, связывающий записи таблиц):
- (tenant_id, deal_id) → deals(tenant_id,id (Identifier — идентификатор объекта или записи));
- (tenant_id, company_id) → companies(tenant_id,id (Identifier — идентификатор объекта или записи));
- (tenant_id, contact_id) → contacts(tenant_id,id (Identifier — идентификатор объекта или записи));
- (tenant_id, lead_id) → leads(tenant_id,id (Identifier — идентификатор объекта или записи)).

Все восемь FK (Foreign Key — внешний ключ, связывающий записи таблиц) имеют ON DELETE RESTRICT. Удаление целевой CRM-сущности (Customer Relationship Management — система управления взаимоотношениями с клиентами) должно предварительно обработать историю в прикладной транзакции, сохранить snapshot и снять target-ссылку; прямое удаление без этой процедуры блокируется ограничением БД.

Snapshot-поля:
- Activity: deal_title_snapshot, company_name_snapshot, contact_name_snapshot, lead_title_snapshot;
- Comment: target_type, target_name.

У Comment действует CHECK ck_comments_single_target_or_snapshot: либо ровно одна активная target-ссылка без snapshot, либо все четыре target-ссылки обнулены и заполнены target_type/target_name.

### 14.6 Связи, которые намеренно не переводятся на Membership или composite tenant FK (Foreign Key — внешний ключ, связывающий записи таблиц)

| Поле | Текущая роль | Причина исключения |
|---|---|---|
| tasks.creator_id → users.id (Identifier — идентификатор объекта или записи) | Создатель задачи | Атрибуция создателя, не назначение |
| activities.author_id → users.id (Identifier — идентификатор объекта или записи) | Автор активности | Атрибуция автора; есть author_name |
| comments.author_id → users.id (Identifier — идентификатор объекта или записи) | Автор комментария | Атрибуция автора; есть author_name |
| deal_transitions.actor_id → users.id (Identifier — идентификатор объекта или записи) | Автор перехода | Атрибуция автора; есть actor_name |
| audit_log.actor_id → users.id (Identifier — идентификатор объекта или записи) | Автор действия аудита | Глобальная атрибуция |
| auth_sessions.user_id → users.id (Identifier — идентификатор объекта или записи) | Владелец сессии | Глобальная учётная запись |
| memberships.user_id → users.id (Identifier — идентификатор объекта или записи) | Глобальная идентичность участника | Tenant scope задаётся Membership |
| audit_log.tenant_id → organizations.id (Identifier — идентификатор объекта или записи) | Контекст организации | Nullable, ON DELETE SET NULL |
| task_templates.tenant_id → organizations.id (Identifier — идентификатор объекта или записи) | Принадлежность шаблона | В таблице нет FK (Foreign Key — внешний ключ, связывающий записи таблиц) на другие CRM-сущности (Customer Relationship Management — система управления взаимоотношениями с клиентами) |

tasks.creator_id остаётся отдельным открытым вопросом: следует определить, нужен ли creator snapshot при удалении пользователя. Это не пропущенная Membership assignment связь.

### 14.7 Служебные таблицы и ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) relationships

- auth_sessions.user_id → users.id (Identifier — идентификатор объекта или записи) ON DELETE CASCADE — глобальная сессия.
- audit_log.tenant_id → organizations.id (Identifier — идентификатор объекта или записи) ON DELETE SET NULL и audit_log.actor_id → users.id (Identifier — идентификатор объекта или записи) ON DELETE SET NULL — журнал сохраняется без обязательного tenant/actor.
- task_templates содержит tenant_id и UNIQUE (tenant_id,name), но не имеет внешних ссылок на другие CRM-таблицы (Customer Relationship Management — система управления взаимоотношениями с клиентами).
- В проверенных backend ORM-моделях (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) не обнаружены декларации relationship(), primaryjoin или secondaryjoin; связи определены колонками и ограничениями. При добавлении ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) relationships их согласованность с составными FK (Foreign Key — внешний ключ, связывающий записи таблиц) нужно проверять отдельно.

### 14.8 Соответствие миграций и фактического состояния

Фактическая цепочка:
- 0019_tenant_composite_unique_keys.py — составные UNIQUE;
- 0020_membership_assignment_foreign_keys.py — четыре Membership assignment FK (Foreign Key — внешний ключ, связывающий записи таблиц);
- 0021_tenant_aware_crm_foreign_keys.py — CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц), включая DealTransition;
- 0022_history_target_snapshots.py — snapshot-поля, CHECK Comment и восемь составных FK (Foreign Key — внешний ключ, связывающий записи таблиц) Activity/Comment.

Каталог PostgreSQL соответствует целевым ограничениям этих миграций. Ревизия 0022_history_snapshots подтверждена запросом к alembic_version. Следовательно, миграции 0019–0022 больше не являются планом на будущее для локальной БД: они уже присутствуют в репозитории и применены локально.

### 14.9 Итог проверки полноты

По Graphify, актуальным SQLAlchemy-моделям, миграциям 0019–0022 и фактическому PostgreSQL catalog новых tenant-scoped межтабличных связей, требующих дополнительного FK (Foreign Key — внешний ключ, связывающий записи таблиц) в текущем наборе моделей, не обнаружено.

Подтверждены:
- 8 составных UNIQUE parent keys;
- 4 Membership assignment FK (Foreign Key — внешний ключ, связывающий записи таблиц);
- 21 CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) tenant-aware FK (Foreign Key — внешний ключ, связывающий записи таблиц), включая сохранённый FK (Foreign Key — внешний ключ, связывающий записи таблиц) task_participants → tasks;
- 8 Activity/Comment target FK (Foreign Key — внешний ключ, связывающий записи таблиц) с RESTRICT;
- отдельные global identity/attribution FK (Foreign Key — внешний ключ, связывающий записи таблиц), не относящиеся к tenant-scoped назначениям.

**Ограничение вывода:** это подтверждает полноту текущей локальной схемы и проверенного snapshot репозитория, но не заменяет повторный preflight на production/другом окружении. Локальная БД на момент прежнего preflight содержала мало данных; сценарии backfill snapshot на заполненных production-данных отдельно не проверялись.

**Итог:** карта tenant-aware связей для текущей реализации Crystal подтверждена. Исходный код, миграции и данные в рамках данного этапа не менялись; изменён только этот документ.
## 15. Финальный предмиграционный аудит бизнес-логики и тестов (27.12.2026)

### 15.1 Итоговый статус

**К миграции на целевое окружение пока НЕ ГОТОВО.** Структурные ограничения 0019–0022 применены и подтверждены на локальной БД, но аудит прикладной готовности выявил блокирующие пробелы. В этом этапе исходный код и схема БД не изменялись.

### 15.2 Блокирующие пробелы

1. **Нет прикладной операции деактивации Membership.** В identity_access/models.py есть Membership.is_active, а в identity_access/service.py — чтение и проверка активного членства, но нет use case/service и endpoint, который деактивирует участника с согласованным поведением.
2. **Нет уведомления о сохранённых назначениях.** Не обнаружена реализация единого уведомления владельцу организации и активным администраторам, которое создаётся один раз, включает Deal.owner, DealParticipant, Task.owner и TaskParticipant и закрывается только после обработки всех назначений.
3. **Сохраняется межмодульный цикл Identity Access ↔ Deals.** identity_access/service.py импортирует deals_service и вызывает seed_default_pipeline() из register_organization(), а deals/service.py импортирует identity_service для проверки участника. Ранее согласованный application-level use case регистрации организации не реализован.
4. **Полный backend test suite не проходит.** Запуск python -m pytest -q: **92 passed, 3 failed**. Падают:
   - tests/test_activities.py::test_activity_feed_and_delete — KeyError: 'memberships' при чтении ответа /auth/me после регистрации;
   - tests/test_activities.py::test_comments_lifecycle — PostgreSQL DeadlockDetectedError при запросе регистрации организации;
   - tests/test_companies.py::test_company_permissions — тот же KeyError: 'memberships'.
   Повторный изолированный запуск test_activity_feed_and_delete воспроизводит KeyError: 'memberships'. Причину ответа регистрации или /auth/me нужно установить до миграционного допуска; тестовый deadlock нужно проверить после устранения причины первого сбоя и исключить влияние оставшегося состояния тестовой БД.
5. **Недостаточно проверен downgrade с реальными snapshot-данными.** tests/test_migrations.py проверяет downgrade base → upgrade head на тестовой БД, но не проверяет защиту 0022 при наличии snapshot-only Comment/Activity и невозможность потерять историю при откате.

### 15.3 Что прошло проверку

- Локальная схема PostgreSQL 18.7 на revision 0022_history_snapshots; catalog FK (Foreign Key — внешний ключ, связывающий записи таблиц) ранее проверен в READ ONLY.
- Миграционная цепочка 0019 → 0020 → 0021 → 0022 и Alembic head согласованы.
- Четыре Membership FK (Foreign Key — внешний ключ, связывающий записи таблиц) используют (tenant_id,user_id) и RESTRICT; деактивация не должна нарушать старые назначения.
- Прикладные проверки создания/изменения новых назначений используют ensure_active_member.
- detach_target_history() фильтрует историю по tenant_id, блокирует найденные строки через FOR UPDATE, сохраняет snapshots и делает flush; commit остаётся за вызывающим delete-сервисом.
- Удаление Company, Contact, Lead и Deal вызывает detach_target_history() до удаления; тесты истории покрывают сохранение комментариев и активностей для всех четырёх типов целей.
- Тесты ограничений включают cross-tenant FK (Foreign Key — внешний ключ, связывающий записи таблиц), сохранение четырёх типов назначений при ручной деактивации Membership, запрет удаления Membership и проверку nullable composite FK (Foreign Key — внешний ключ, связывающий записи таблиц).

### 15.4 Обязательные условия допуска к миграции

Перед допуском нужно выполнить и подтвердить:
1. Реализовать согласованный application use case деактивации Membership и endpoint; не удалять прежние назначения.
2. Реализовать модель/сервис общего уведомления с адресатами owner + все активные admins, единичным созданием и автоматическим закрытием только при нулевом количестве необработанных назначений.
3. Добавить тесты на полный lifecycle уведомления, частичную/полную обработку всех четырёх типов назначений, tenant isolation адресатов и повторный вызов деактивации.
4. Разорвать цикл Identity Access ↔ Deals через application-level orchestration регистрации организации либо отдельно зафиксировать и принять это архитектурное исключение до миграционного допуска.
5. Установить причину двух KeyError: 'memberships' и deadlock; повторить полный pytest -q до результата без ошибок.
6. Добавить тест downgrade 0022 при наличии snapshot-данных и подтвердить, что откат останавливается без потери истории.
7. Выполнить production preflight на целевой БД непосредственно перед запуском: версия PostgreSQL, текущая Alembic revision, orphan/cross-tenant checks, дубликаты под составные UNIQUE, блокировки/объём таблиц и резервная копия. Локальный preflight не заменяет проверку production.

### 15.5 Файлы, которые требуют реализации или исправления

- backend/app/modules/identity_access/service.py — Membership lifecycle и устранение прямой зависимости регистрации от Deals.
- backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/ — endpoint деактивации участника.
- backend/app/modules/notifications/ — согласованная модель и логика уведомления (модуль/контракт требуется определить по текущей архитектуре).
- backend/app/modules/deals/service.py — публичный контракт проверки членства и удаление обратного импорта из Identity Access.
- backend/tests/test_activities.py, backend/tests/test_companies.py — устранение воспроизводимых ошибок тестов.
- backend/tests/test_db_constraints.py и отдельные тесты Membership/notifications — расширение сценариев.
- backend/tests/test_migrations.py — downgrade guard при snapshot-only истории.

**Заключение:** tenant-aware схема локально мигрирована и структурно подтверждена, но весь Crystal ещё не прошёл предмиграционный допуск. Не запускать миграции на production/целевой базе до закрытия пунктов 1–7 раздела 15 и повторного успешного полного набора тестов.


## 16. Реализация блокирующих пунктов и повторная проверка (27.12.2026)

### 16.1 Изменения в коде

1. Регистрация организации вынесена в application use case:
   - добавлен `backend/app/application/identity_access/register_organization.py`;
   - endpoint регистрации использует application use case;
   - удалён импорт `deals_service` из `identity_access/service.py`;
   - создание Organization, User, Membership, стартовой воронки, AuditLog и AuthSession остаётся в одной транзакции.
   - направление зависимости теперь одностороннее: application orchestration → Identity Access и Deals; обратного импорта Deals из Identity Access нет.

2. Реализована деактивация Membership:
   - `POST /api/v1/organizations/members/{user_id}/deactivate`;
   - нельзя деактивировать собственное членство или членство владельца;
   - прежние Deal.owner, DealParticipant, Task.owner, TaskParticipant сохраняются;
   - повторная деактивация идемпотентна.

3. Реализованы общее уведомление и ручная обработка назначений:
   - таблицы `membership_deactivation_notices` и `membership_deactivation_assignments`;
   - один агрегат уведомления на деактивированного участника в tenant;
   - доступ владельца и активных администраторов через `membership.manage`; обычные участники не получают доступ;
   - уведомление включает ответственных и дополнительных участников сделок и задач;
   - назначение обрабатывается переназначением на активного участника или ручным снятием;
   - частичная обработка не закрывает уведомление; полная обработка закрывает автоматически;
   - отдельного endpoint ручного закрытия нет;
   - в интерфейсе добавлена панель уведомлений в quick access.

4. Добавлена миграция `0023_membership_notices`:
   - создаёт таблицы уведомлений и назначений;
   - сохраняет tenant-scoped FK (Foreign Key — внешний ключ, связывающий записи таблиц) на Membership и уведомление;
   - downgrade блокируется, если существуют уведомления, чтобы не потерять историю обработки.
   - миграция применена к локальной БД; production не затрагивался.

### 16.2 Новые тесты

- `backend/tests/test_membership_lifecycle.py`:
  - сохранение пяти назначений (Deal owner, Deal participant, Task owner, Task helper, Task observer);
  - отсутствие дублирования уведомления при повторной деактивации;
  - частичная обработка оставляет уведомление открытым;
  - полная обработка закрывает уведомление;
  - проверка фактического переназначения в БД;
  - уведомление доступно администратору и недоступно обычному участнику.
- `backend/tests/test_migrations.py`:
  - downgrade 0022 блокируется при snapshot-only Activity;
  - downgrade 0023 блокируется при наличии уведомления.

### 16.3 Результаты проверок

- Полный backend: `99 passed`, 1 стороннее предупреждение Starlette/httpx, 0 failed.
- Ruff по всему backend: успешно.
- Mypy по `backend/app`: 80 source files, ошибок нет.
- Frontend `npm run type-check`: успешно.
- Frontend `npm run lint`: 0 warnings, 0 errors.
- Frontend `npm run build`: успешно. Сборка выводит существующие предупреждения Dart Sass deprecation и unresolved font URL (Uniform Resource Locator — адрес ресурса в сети); сборку они не остановили.
- `alembic current`: `0023_membership_notices (head)`.
- `alembic check`: `No new upgrade operations detected`.
- Ранее зафиксированные три падения тестов в последнем полном прогоне не воспроизвелись. Причина прежнего нестабильного состояния тестовой БД отдельно не доказана; текущий полный прогон чистый.

### 16.4 Что ещё требуется до допуска production

**Статус: локальная реализация и проверки пройдены; production migration readiness ещё не подтверждён.**

Остался обязательный шаг на целевом окружении:
1. Получить доступ к целевой БД и выполнить read-only preflight на её фактической схеме и данных.
2. Проверить PostgreSQL version, Alembic revision, orphan/cross-tenant данные, дубликаты ключей, объём таблиц и ожидаемые блокировки.
3. Подтвердить актуальную резервную копию и согласованное окно миграции.
4. После preflight повторно проверить, что целевая база соответствует предпосылкам миграции 0023 и всей цепочки 0019–0023.

Локальное применение 0023 не означает применение миграции на production. До успешного production preflight статус **«Готов к миграции»** не выставлять.
