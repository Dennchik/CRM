# Спецификация миграций tenant-aware FK Crystal

**Статус:** проект технического решения, не инструкция к немедленному запуску.  
**База для анализа:** исходный код моделей и миграций до `0018_task_templates`, Graphify snapshot `ebb299b30bd0ec877d530eab9087557154e60d7f`, результаты локального READ ONLY preflight от 27.12.2026.  
**Изменения:** только этот документ. Исходный код, миграции и база данных не изменялись.

## 1. Цель и границы

Обеспечить ограничениями PostgreSQL, чтобы любая ссылка между tenant-сущностями указывала на запись той же организации. Для назначений сотрудников использовать Membership, а не прямую ссылку на User.

Правила, которые считаются согласованными:
- деактивация Membership не удаляет назначения;
- назначение на неактивного участника сохраняется до ручной обработки;
- новые назначения на неактивное Membership запрещаются сервисным слоем;
- физическое удаление Membership запрещено, пока существуют назначения;
- история активностей и комментариев сохраняется после удаления CRM-сущности; ссылка снимается, название сущности остаётся снимком;
- исходный код и миграции не менять до отдельного подтверждения.

Вне объёма: миграции/реализация уведомлений о неразобранных назначениях, изменения UI, общая реорганизация транзакций и другие доменные улучшения.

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
| contact_company_links.company_id | companies.id | нет | CASCADE |
| contact_company_links.contact_id | contacts.id | нет | CASCADE |
| leads.company_id | companies.id | да | SET NULL |
| leads.contact_id | contacts.id | да | SET NULL |
| pipeline_stages.pipeline_id | pipelines.id | нет | CASCADE |
| deals.stage_id | pipeline_stages.id | нет | RESTRICT |
| deals.company_id | companies.id | да | SET NULL |
| deals.contact_id | contacts.id | да | SET NULL |
| deals.lead_id | leads.id | да | SET NULL |
| deals.owner_id | users.id | да | SET NULL |
| deal_participants.deal_id | deals.id | нет | CASCADE |
| deal_participants.user_id | users.id | нет | CASCADE |
| tasks.owner_id | users.id | да | SET NULL |
| tasks.deal_id | deals.id | да | SET NULL |
| tasks.project_id | projects.id | да | SET NULL |
| tasks.company_id | companies.id | да | SET NULL |
| tasks.contact_id | contacts.id | да | SET NULL |
| tasks.lead_id | leads.id | да | SET NULL |
| task_tags.task_id | tasks.id | нет | CASCADE |
| task_tags.tag_id | tags.id | нет | CASCADE |
| task_participants.task_id | (tenant_id,task_id) → tasks(tenant_id,id) | нет | CASCADE |
| task_participants.user_id | users.id | нет | CASCADE |
| activities.deal_id/company_id/contact_id/lead_id | соответствующие id | да | SET NULL |
| comments.deal_id/company_id/contact_id/lead_id | соответствующие id | да | CASCADE |

Все перечисленные tenant-сущности наследуют tenant_id из TenantEntityMixin. Tenant_id дочерних записей отдельно ссылается на organizations.id с CASCADE. Таблица `task_templates` также имеет tenant_id, но не содержит ссылок на другие CRM-сущности; `audit_log` имеет nullable tenant context и рассматривается отдельно. Полная классификация приведена в разделе 13.

**Важно:** фактические имена существующих FK получены из PostgreSQL catalog и зафиксированы в разделе 12.3. Перед каждой миграцией их всё равно необходимо сверить с целевой БД, поскольку окружения могут отличаться. Имена новых ограничений ниже — целевые стабильные имена.

## 3. Составные UNIQUE, этап A

Добавить ограничения:

| Таблица | Колонки | Имя |
|---|---|---|
| companies | (tenant_id, id) | uq_companies_tenant_id_id |
| contacts | (tenant_id, id) | uq_contacts_tenant_id_id |
| deals | (tenant_id, id) | uq_deals_tenant_id_id |
| leads | (tenant_id, id) | uq_leads_tenant_id_id |
| pipeline_stages | (tenant_id, id) | uq_pipeline_stages_tenant_id_id |
| pipelines | (tenant_id, id) | uq_pipelines_tenant_id_id |
| projects | (tenant_id, id) | uq_projects_tenant_id_id |
| tags | (tenant_id, id) | uq_tags_tenant_id_id |

Не создавать повторные ключи для tasks и memberships. UUID id остаётся первичным ключом; составной UNIQUE нужен не вместо PK, а как допустимая цель для составного FK.

Перед созданием проверить дубли `GROUP BY tenant_id,id HAVING count(*) > 1` для каждой таблицы. При текущей схеме с глобальным PK такие дубли структурно невозможны, но проверка остаётся частью preflight.

## 4. Назначения сотрудников через Membership, этап B

Целевой принцип: колонка с user UUID сохраняет своё имя для совместимости API, но составной FK связывает пару `(tenant_id,user_id)` с `memberships(tenant_id,user_id)`.

| Дочерняя таблица | Колонки FK | Родитель | Nullable | Целевое ON DELETE | Имя |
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

FK не должен проверять `is_active = true`. Деактивация меняет только is_active и не должна нарушать FK. Проверка активности остаётся в сервисах при создании/изменении назначения.

### 4.1 Дополнительные требования к Membership

- Сохранить `uq_memberships_tenant_user`.
- Не менять FK Membership → organizations/users в рамках этой миграции.
- Перед физическим удалением Membership сервис должен проверить все четыре вида назначений и связанные уведомления/историю.
- Удаление User, на которого ссылается Membership, через текущий `memberships.user_id ON DELETE CASCADE` может быть остановлено цепочкой RESTRICT от назначений. Это ожидаемый защитный эффект; сценарий удаления User должен быть отдельно определён.
- Проверить, что сервисы назначений выбирают Membership по tenant_id + user_id и требуют is_active=true только для новых/изменяемых назначений.

## 5. Tenant-aware FK CRM-связей, этап C

Целевые имена используют шаблон `fk_<child>_<relation>_tenant`. Для каждой связи tenant_id входит в обе стороны FK. Колонки tenant_id не nullable, поэтому действие SET NULL ко всей паре недопустимо: оно попыталось бы обнулить tenant_id.

| Дочерняя таблица | Колонки дочернего FK | Родительский ключ | Nullable | Целевое действие |
|---|---|---|---:|---|
| contact_company_links | (tenant_id, company_id) | companies(tenant_id,id) | нет | CASCADE |
| contact_company_links | (tenant_id, contact_id) | contacts(tenant_id,id) | нет | CASCADE |
| leads | (tenant_id, company_id) | companies(tenant_id,id) | да | SET NULL только company_id; см. примечание |
| leads | (tenant_id, contact_id) | contacts(tenant_id,id) | да | SET NULL только contact_id; см. примечание |
| pipeline_stages | (tenant_id, pipeline_id) | pipelines(tenant_id,id) | нет | CASCADE |
| deals | (tenant_id, stage_id) | pipeline_stages(tenant_id,id) | нет | RESTRICT |
| deals | (tenant_id, company_id) | companies(tenant_id,id) | да | SET NULL только company_id; см. примечание |
| deals | (tenant_id, contact_id) | contacts(tenant_id,id) | да | SET NULL только contact_id; см. примечание |
| deals | (tenant_id, lead_id) | leads(tenant_id,id) | да | SET NULL только lead_id; см. примечание |
| deal_participants | (tenant_id, deal_id) | deals(tenant_id,id) | нет | CASCADE |
| tasks | (tenant_id, deal_id) | deals(tenant_id,id) | да | SET NULL только deal_id; см. примечание |
| tasks | (tenant_id, project_id) | projects(tenant_id,id) | да | SET NULL только project_id; см. примечание |
| tasks | (tenant_id, company_id) | companies(tenant_id,id) | да | SET NULL только company_id; см. примечание |
| tasks | (tenant_id, contact_id) | contacts(tenant_id,id) | да | SET NULL только contact_id; см. примечание |
| tasks | (tenant_id, lead_id) | leads(tenant_id,id) | да | SET NULL только lead_id; см. примечание |
| task_tags | (tenant_id, task_id) | tasks(tenant_id,id) | нет | CASCADE |
| task_tags | (tenant_id, tag_id) | tags(tenant_id,id) | нет | CASCADE |
| task_participants | (tenant_id, task_id) | tasks(tenant_id,id) | нет | CASCADE |

Для FK с nullable target PostgreSQL должен обнулять только целевую колонку, оставляя tenant_id. В PostgreSQL это возможно через column-list в действии `ON DELETE SET NULL (target_column)` для поддерживаемых версий сервера. До фиксации миграции проверить фактическую версию PostgreSQL и поддержку синтаксиса. Если версия не поддерживает column-list, использовать альтернативу: RESTRICT FK и явное обнуление ссылки в доменном сервисе в той же транзакции перед удалением родителя. Не применять обычный составной `ON DELETE SET NULL` ко всей паре.

Для `task_participants.task_id` составной FK уже присутствует в модели и имеет имя `fk_task_participants_tenant_task`; миграция должна сверить реальную БД и не создавать дубликат. Его нужно сохранить.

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

Перед созданием проверить индексы на дочерних FK-колонках. Существующие индексы с tenant_id + target_id в большинстве перечисленных таблиц уже присутствуют; не создавать дублирующие индексы без проверки плана запросов.

## 6. История активностей и комментариев — отдельный этап D (блокирующий)

Не включать Activity и Comment в обычную миграцию tenant-aware FK до реализации стратегии snapshot.

### 6.1 Текущее состояние и конфликт

- Activity target FK сейчас `ON DELETE SET NULL`, но модель не содержит snapshot-названия связанной сущности.
- Comment target FK сейчас `ON DELETE CASCADE`; физическое удаление сущности уничтожает комментарий.
- Comment имеет CHECK `ck_comments_single_target`: ровно одна из deal_id/company_id/contact_id/lead_id должна быть NOT NULL.
- Поэтому простое обнуление target_id у Comment нарушит CHECK.
- Существующий тест `backend/tests/test_activities.py::test_comments_lifecycle` ожидает каскадное удаление комментария и должен быть изменён в рамках реализации согласованного поведения.

### 6.2 Предлагаемая модель сохранения

Добавить в обе таблицы snapshot-поля:
- `target_type` — тип исходной сущности: deal/company/contact/lead;
- `target_name` — название/имя сущности на момент отвязки.

Точные типы/длины и отображаемый fallback должны быть закреплены в реализации после проверки схем DTO/UI. Для Comment CHECK заменить на правило: допустим ровно один активный target FK либо snapshot-only запись с target_type + target_name. Для Activity допускается отсутствие активных target FK при наличии snapshot.

Удаление сущности должно выполняться доменной операцией в одной транзакции:
1. найти связанные Activity и Comment по tenant_id;
2. записать target_type и target_name до удаления сущности;
3. обнулить только соответствующий target_id;
4. удалить сущность;
5. зафиксировать транзакцию.

Для таких target FK после миграции использовать составные tenant-aware FK с RESTRICT/NO ACTION, чтобы БД не обнуляла ссылки без snapshot. Snapshot-операция выполняется приложением до DELETE. Это предотвращает обход логики через обычный каскад и обеспечивает сохранность текста и названия.

Для Activity/Comment нужны отдельные составные FK:
- (tenant_id, deal_id) → deals(tenant_id,id);
- (tenant_id, company_id) → companies(tenant_id,id);
- (tenant_id, contact_id) → contacts(tenant_id,id);
- (tenant_id, lead_id) → leads(tenant_id,id).

Имена по шаблону `fk_<table>_<target>_tenant`. В миграции следует явно удалить старые FK после проверки их реальных имён и создать новые. Все target_id nullable.

### 6.3 Вопрос, требующий решения перед реализацией

Снимок названия должен сохранять именно название на момент удаления, а не актуальное название (его уже не существует). Для сущности без названия использовать стабильный человекочитаемый fallback. Нужен также выбор формата `target_type`: VARCHAR с CHECK или PostgreSQL enum. Предпочтителен VARCHAR + CHECK для простоты последующих расширений.

## 7. Последовательность миграций

Рекомендуемая последовательность — отдельные миграции, не одна большая:

1. **0019_tenant_composite_unique_keys** — восемь UNIQUE по (tenant_id,id).
2. **0020_membership_assignment_foreign_keys** — четыре назначения на Membership. Перед миграцией выполнить preflight и убедиться, что Membership существует для каждой пары tenant/user.
3. **0021_tenant_aware_crm_foreign_keys** — связи из раздела 5, исключая Activity/Comment. Учитывать поддержку column-list SET NULL или применить сервисную альтернативу.
4. **0022_history_target_snapshots** — поля snapshot, изменение CHECK Comment, tenant-aware FK для Activity/Comment с RESTRICT; порядок backfill/constraint должен соответствовать действующим данным.
5. Отдельный этап изменения сервисов/тестов для snapshot-before-delete, запрета удаления Membership с назначениями, проверок активности новых назначений и обновления уведомления о назначениях. Это не миграция БД и требует отдельного подтверждения.

Номера 0019–0022 предварительные: перед созданием проверить, что ветка миграций по-прежнему заканчивается на `0018_task_templates`.

## 8. Обязательные preflight-проверки перед каждой миграцией

### 8.1 Каталог существующих FK и их имена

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
- Для FK на крупных таблицах рассмотреть `ADD CONSTRAINT ... NOT VALID`, затем отдельный `VALIDATE CONSTRAINT`. Это не отменяет предварительную проверку данных и требует корректного управления транзакциями Alembic.
- Согласовать окно обслуживания, таймауты блокировок и мониторинг долгих транзакций.

## 9. Тестовая матрица

| Сценарий | Ожидаемый результат |
|---|---|
| FK на родителя того же tenant | Успех |
| FK на родителя другого tenant | Ошибка PostgreSQL |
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

Нужны DB-level тесты на прямую вставку cross-tenant FK, а не только API-тесты с несуществующим UUID. Для всех типов связей должны быть реальные записи двух разных организаций.

## 10. Известные риски и открытые вопросы

1. **PostgreSQL version / SET NULL column-list.** До окончательного DDL подтвердить версию сервера. Иначе использовать RESTRICT + явное снятие ссылки в сервисе.
2. **Удаление User.** Текущий Membership.user_id CASCADE в сочетании с RESTRICT назначений блокирует удаление пользователя при неразобранных назначениях. Это соответствует запрету потери назначений, но UX/операция удаления User должна быть описана отдельно.
3. **Удаление Organization.** TenantEntityMixin и Membership ссылаются на Organization с CASCADE. Удаление всей организации удалит и её данные; политика удаления/архивации организации находится вне текущего объёма и должна быть подтверждена отдельно.
4. **История.** В локальной базе на дату preflight Activity и Comment пусты; backfill на реальных исторических данных пока не проверен.
5. **ORM.** После изменения миграций нужно синхронно обновить ForeignKeyConstraint в моделях. Для составных FK SQLAlchemy relationship может потребовать явного primaryjoin/foreign_keys, иначе ORM может неоднозначно сопоставить tenant_id.
6. **Сервисы и JOIN.** Составной FK обеспечивает целостность записи, но запросы должны сохранять tenant-фильтрацию и использовать tenant-aware join по обеим колонкам там, где это необходимо.
7. **Существующие FK имена.** Имена из локального PostgreSQL catalog зафиксированы в разделе 12.3. Перед написанием и запуском миграций обязательно повторить сверку на целевой БД; локальные имена нельзя автоматически считать идентичными production.
8. **Миграции и код — единый релизный контракт.** Нельзя выкатывать tenant-aware ограничения отдельно от совместимого ORM и сервисной логики.

## 11. Итоговое решение

Технически безопасный путь: сначала добавить составные ключи, затем перевести назначения на Membership, затем обычные CRM-связи, и только после согласования snapshot-модели — Activity/Comment. Деактивация Membership не затрагивает FK, а физическое удаление членства блокируется при наличии ссылок.

**На этом этапе ничего не реализовано.** Документ фиксирует карту целевых связей и последовательность. Локальные имена FK и версия PostgreSQL проверены и зафиксированы в разделе 12; перед миграциями необходим повторный preflight целевого окружения и отдельное согласование snapshot-полей.


## 12. Дополнение после проверки PostgreSQL catalog (27.12.2026)

Проверка выполнена на локальной БД `crystal_crm` в схеме `public`. Соединение переведено в `BEGIN READ ONLY`; после чтения каталога выполнен `ROLLBACK`. DDL/DML не выполнялись.

### 12.1 Версия PostgreSQL

- `server_version = 18.7`
- `server_version_num = 180007`

PostgreSQL 18 поддерживает column-list для `ON DELETE SET NULL (target_column)`. Следовательно, для nullable CRM-ссылок можно сохранить `tenant_id` и обнулять только nullable target_id. Это снимает ранее отмеченный version blocker для локальной среды. Перед production rollout версию production-сервера всё равно нужно проверить отдельно.

### 12.2 Обнаруженное упущение: DealTransition

В первоначальную карту связей не были включены три ссылки таблицы `deal_transitions`. Это отдельная tenant-owned история переходов сделки, поэтому её также необходимо защитить:

| Дочерняя таблица | Колонки | Родитель | Nullable | Целевое действие | Имя нового FK |
|---|---|---|---:|---|---|
| deal_transitions | (tenant_id, deal_id) | deals(tenant_id,id) | нет | CASCADE | fk_deal_transitions_deal_tenant |
| deal_transitions | (tenant_id, from_stage_id) | pipeline_stages(tenant_id,id) | да | SET NULL (from_stage_id) | fk_deal_transitions_from_stage_tenant |
| deal_transitions | (tenant_id, to_stage_id) | pipeline_stages(tenant_id,id) | да | SET NULL (to_stage_id) | fk_deal_transitions_to_stage_tenant |

Снимки `from_stage_name`, `to_stage_name` и `actor_name` уже предусмотрены моделью DealTransition. При удалении этапа допускается обнулить только stage_id, сохранив tenant_id и snapshot названия. Ссылку `deal_id` удаление сделки каскадно удаляет вместе с её историей переходов — это соответствует текущей модели истории сделки, которая не является самостоятельной историей после удаления самой сделки. Это отличается от согласованного правила для Activity и Comment.

Итого к разделу 5 добавляются три связи. Число обычных CRM tenant-aware FK из первоначального перечня увеличивается с 18 до 21, не считая Activity/Comment и четырёх Membership assignment FK.

### 12.3 Фактические имена существующих FK в PostgreSQL

Ниже — имена, которые реально вернул `pg_constraint`. В будущих миграциях удалять именно эти ограничения, если они ещё существуют на момент upgrade.

| Таблица | Существующий FK | Текущая ссылка |
|---|---|---|
| contact_company_links | fk_contact_company_links_company_id_companies | company_id → companies.id CASCADE |
| contact_company_links | fk_contact_company_links_contact_id_contacts | contact_id → contacts.id CASCADE |
| leads | fk_leads_company_id_companies | company_id → companies.id SET NULL |
| leads | fk_leads_contact_id_contacts | contact_id → contacts.id SET NULL |
| pipeline_stages | fk_pipeline_stages_pipeline_id_pipelines | pipeline_id → pipelines.id CASCADE |
| deals | fk_deals_stage_id_pipeline_stages | stage_id → pipeline_stages.id RESTRICT |
| deals | fk_deals_company_id_companies | company_id → companies.id SET NULL |
| deals | fk_deals_contact_id_contacts | contact_id → contacts.id SET NULL |
| deals | fk_deals_lead_id_leads | lead_id → leads.id SET NULL |
| deals | fk_deals_owner_id_users | owner_id → users.id SET NULL |
| deal_participants | fk_deal_participants_deal_id_deals | deal_id → deals.id CASCADE |
| deal_participants | fk_deal_participants_user_id_users | user_id → users.id CASCADE |
| tasks | fk_tasks_owner_id_users | owner_id → users.id SET NULL |
| tasks | fk_tasks_deal_id_deals | deal_id → deals.id SET NULL |
| tasks | fk_tasks_project_id_projects | project_id → projects.id SET NULL |
| tasks | fk_tasks_company_id_companies | company_id → companies.id SET NULL |
| tasks | fk_tasks_contact_id_contacts | contact_id → contacts.id SET NULL |
| tasks | fk_tasks_lead_id_leads | lead_id → leads.id SET NULL |
| task_tags | fk_task_tags_task_id_tasks | task_id → tasks.id CASCADE |
| task_tags | fk_task_tags_tag_id_tags | tag_id → tags.id CASCADE |
| task_participants | fk_task_participants_tenant_task | (tenant_id,task_id) → tasks(tenant_id,id) CASCADE; оставить |
| task_participants | fk_task_participants_user_id_users | user_id → users.id CASCADE |
| deal_transitions | fk_deal_transitions_deal_id_deals | deal_id → deals.id CASCADE |
| deal_transitions | fk_deal_transitions_from_stage_id_pipeline_stages | from_stage_id → pipeline_stages.id SET NULL |
| deal_transitions | fk_deal_transitions_to_stage_id_pipeline_stages | to_stage_id → pipeline_stages.id SET NULL |
| activities | fk_activities_deal_id_deals | deal_id → deals.id SET NULL |
| activities | fk_activities_company_id_companies | company_id → companies.id SET NULL |
| activities | fk_activities_contact_id_contacts | contact_id → contacts.id SET NULL |
| activities | fk_activities_lead_id_leads | lead_id → leads.id SET NULL |
| comments | fk_comments_deal_id_deals | deal_id → deals.id CASCADE |
| comments | fk_comments_company_id_companies | company_id → companies.id CASCADE |
| comments | fk_comments_contact_id_contacts | contact_id → contacts.id CASCADE |
| comments | fk_comments_lead_id_leads | lead_id → leads.id CASCADE |

Служебные FK на `tenant_id → organizations.id`, `author_id/actor_id/creator_id → users.id` не включены в таблицу замены tenant-to-tenant связей. Они не являются ссылками на CRM-родительские сущности или назначениями сотрудников. Для авторства/создателя требуется отдельная политика сохранения атрибуции; не переводить их автоматически на Membership в рамках этой миграции.

### 12.4 Дополнительная связь Task creator

У таблицы tasks существует `creator_id → users.id ON DELETE SET NULL` (`fk_tasks_creator_id_users`). Это поле фиксирует создателя, а не текущего ответственного/участника. В текущую Membership assignment migration оно не включается. Перед отдельной работой с удалением пользователей следует проверить наличие creator snapshot и определить, должна ли атрибуция создателя сохраняться аналогично author_name в Activity/Comment.

### 12.5 Что теперь известно о реальных именах

Проверка каталога подтвердила стандартный шаблон имён FK, используемый текущей БД, например `fk_deals_owner_id_users`, `fk_tasks_owner_id_users`, `fk_task_participants_tenant_task`. Все FK, которые перечислены в таблице 12.3, на момент проверки были `convalidated = true`.

Наличие FK на таблице task_participants уже подтверждено и должно быть сохранено, а не пересоздано. Участники сделок пока защищены только отдельными FK deal_id → deals.id и user_id → users.id; составной tenant-aware FK отсутствует.

### 12.6 Временный диагностический скрипт

Для чтения catalog использовался временный файл:
`backend\_readonly_fk_catalog_check.py`.

После завершения проверки временный скрипт удалён. Он не является частью приложения или миграций.


## 13. Финальная проверка полноты карты связей (27.12.2026)

Проверка выполнена после повторного обхода backend-моделей через Graphify и прямого сопоставления ORM-объявлений с каталогом PostgreSQL. В файловом обходе анализировались только Python-файлы backend; `node_modules` и Vite не затрагивались. Каталог БД читался в транзакции `BEGIN READ ONLY` с последующим `ROLLBACK`. Временный диагностический скрипт удалён. Исходный код, миграции и данные не изменялись.

### 13.1 Полный перечень таблиц с tenant_id

В локальной схеме public обнаружено 19 таблиц с колонкой `tenant_id`:

| Таблица | Модель / происхождение tenant_id | Классификация |
|---|---|---|
| activities | Activity, TenantEntityMixin | Tenant-owned CRM history |
| comments | Comment, TenantEntityMixin | Tenant-owned CRM history |
| companies | Company, TenantEntityMixin | Tenant-owned CRM entity |
| contact_company_links | ContactCompanyLink, TenantEntityMixin | Tenant-owned association |
| contacts | Contact, TenantEntityMixin | Tenant-owned CRM entity |
| deal_participants | DealParticipant, TenantEntityMixin | Tenant-owned assignment association |
| deal_transitions | DealTransition, TenantEntityMixin | Tenant-owned deal history |
| deals | Deal, TenantEntityMixin | Tenant-owned CRM entity |
| leads | Lead, TenantEntityMixin | Tenant-owned CRM entity |
| memberships | Membership, отдельная модель | Членство пользователя в организации |
| pipeline_stages | PipelineStage, TenantEntityMixin | Tenant-owned child entity |
| pipelines | Pipeline, TenantEntityMixin | Tenant-owned CRM entity |
| projects | Project, TenantEntityMixin | Tenant-owned task entity |
| tags | Tag, TenantEntityMixin | Tenant-owned dictionary |
| task_participants | TaskParticipant, TenantEntityMixin | Tenant-owned assignment association |
| task_tags | TaskTag, TenantEntityMixin | Tenant-owned association |
| task_templates | TaskTemplate, TenantEntityMixin | Tenant-owned template |
| tasks | Task, TenantEntityMixin | Tenant-owned CRM entity |
| audit_log | AuditLog, отдельная модель | Глобальный журнал с необязательным tenant context |

Все 17 моделей, использующих TenantEntityMixin, получают обязательный FK `tenant_id → organizations.id ON DELETE CASCADE`. Membership имеет такой же обязательный FK, но не наследует TenantEntityMixin. AuditLog отличается: `tenant_id` nullable и ссылается на Organization через `ON DELETE SET NULL`; это контекст аудита, а не tenant-owned сущность с обязательной принадлежностью.

Дополнительные таблицы без tenant_id:
- `organizations` — корневая сущность организации;
- `users` — глобальная учётная запись;
- `auth_sessions` — глобальная сессия пользователя;
- `alembic_version` — служебная таблица Alembic.

### 13.2 Проверка ранее не охваченных таблиц

**task_templates**
- Модель: `backend/app/modules/tasks/models.py`, `TaskTemplate`.
- Содержит tenant_id через TenantEntityMixin, собственные UNIQUE `(tenant_id,name)` и FK tenant_id → organizations.
- Не содержит FK на Task, User, Membership или другую CRM-сущность.
- Вывод: отдельный tenant-aware межтабличный FK не требуется; таблица уже изолирована обязательным tenant_id. UNIQUE `(tenant_id,id)` для неё не нужен, пока на неё не ссылаются составные FK.

**audit_log**
- Модель: `backend/app/modules/audit/models.py`, `AuditLog`.
- FK: `tenant_id → organizations.id ON DELETE SET NULL`, nullable; `actor_id → users.id ON DELETE SET NULL`, nullable.
- Это журнал с необязательным контекстом организации. actor_id — атрибуция автора события, не назначение сотрудника.
- Вывод: не включать в Membership assignment FK и не переводить tenant_id на composite FK. При удалении организации текущая модель сохраняет запись аудита, снимая tenant context. Это поведение следует сохранить, если отдельной политикой аудита не будет установлено иное.

**auth_sessions и users**
- `users` — глобальная учётная запись, tenant_id отсутствует.
- `auth_sessions` — глобальная сессия, содержит только FK `user_id → users.id ON DELETE CASCADE`; tenant_id отсутствует.
- Вывод: не являются tenant-owned CRM таблицами; composite tenant FK не применим. Удаление User отзывает/удаляет его сессии, что соответствует текущей модели.

**memberships**
- Имеет UNIQUE `(tenant_id,user_id)` и два обычных FK: tenant_id → organizations, user_id → users.
- Уже существующий UNIQUE является целевым ключом для четырёх назначений, перечисленных в разделе 4. Отдельный UNIQUE `(tenant_id,id)` не нужен.

### 13.3 Полнота карты межтабличных связей

Сопоставление моделей и PostgreSQL catalog подтверждает следующий состав:

1. **21 обычная CRM tenant-aware связь** из раздела 5, включая три связи DealTransition из раздела 12.2.
2. **4 назначения Membership** из раздела 4: Deal.owner, Task.owner, DealParticipant.user и TaskParticipant.user.
3. **8 target-связей Activity/Comment** (по четыре на каждую модель) — отдельный этап snapshot из раздела 6.
4. **1 существующий composite FK** `task_participants(tenant_id,task_id) → tasks(tenant_id,id)`; сохранить без дублирования.
5. **Tenant root FK** от tenant-owned таблиц к organizations — обязательный базовый FK, а не связь между CRM-сущностями.
6. **Global identity/attribution FK** на users: AuthSession.user_id, Membership.user_id, Deal/Task owner и participant user_id, Task.creator_id, Activity/Comment author_id, DealTransition.actor_id, AuditLog.actor_id. Из них только четыре поля назначения переводятся на Membership. Creator/author/actor остаются отдельной политикой атрибуции.

Дополнительно проверены все FK в каталоге, включая служебные связи на organizations и users. Все найденные FK имели `convalidated = true`. В моделях backend не обнаружены декларации SQLAlchemy `relationship()`, `primaryjoin` или `secondaryjoin`; связи сейчас заданы на уровне колонок и ограничений. Следовательно, в текущих моделях нет ORM relationship-конфигураций, которые нужно дополнительно синхронизировать с составными FK. После их будущего добавления/введения relationship это потребуется пересмотреть.

### 13.4 Подтверждённые исключения — не пропуски миграции

| Поле / связь | Почему не включается в tenant-aware CRM FK |
|---|---|
| `tasks.creator_id → users.id` | Создатель задачи, не исполнитель и не участник. Требует отдельной политики сохранения creator attribution. |
| `activities.author_id → users.id` | Автор активности; уже есть author_name snapshot. Не назначение. |
| `comments.author_id → users.id` | Автор комментария; уже есть author_name snapshot. Не назначение. |
| `deal_transitions.actor_id → users.id` | Автор перехода; есть actor_name snapshot. Не назначение. |
| `audit_log.actor_id → users.id` | Атрибуция действия в глобальном журнале. |
| `auth_sessions.user_id → users.id` | Глобальная связь сессии с учётной записью. |
| `memberships.user_id → users.id` | Глобальная идентичность участника; tenant scope задаётся парой Membership (tenant_id,user_id). |
| `audit_log.tenant_id → organizations.id` | Nullable контекст аудита с SET NULL, не обязательная tenant ownership. |
| `task_templates.tenant_id → organizations.id` | Шаблон не имеет ссылок на другие CRM-сущности; обязательная tenant ownership уже обеспечена. |

### 13.5 Сверка ORM и PostgreSQL catalog

Каталог локальной БД содержит 22 прикладные таблицы (плюс `alembic_version`). Их состав согласуется с найденными декларациями моделей. Все FK, перечисленные в каталоге, валидированы. Проверка подтвердила:
- `task_participants` уже имеет composite FK на tasks;
- `deal_participants` такого FK пока не имеет;
- `task_tags` пока имеет два отдельных FK на tasks и tags;
- `deal_transitions` содержит три обычных FK на deals/pipeline_stages;
- `audit_log` имеет два nullable FK на organizations/users;
- `task_templates` не содержит дополнительных FK кроме tenant_id из TenantEntityMixin.

В разделах 2, 4, 5, 6 и 12 следует руководствоваться фактическим составом связей, зафиксированным здесь и в предыдущих дополнениях. В частности, отсутствие task_templates в таблицах межтабличных связей является ожидаемым, а не пропуском.

### 13.6 Итог финальной проверки

Карта межтабличных связей для текущего набора backend-моделей и локальной схемы PostgreSQL полна в пределах проверенного состояния репозитория и БД. Новых CRM target-связей, требующих добавления в миграции 0019–0022, кроме уже внесённых DealTransition, не обнаружено.

Остаются отдельные вопросы проектирования, не являющиеся пропущенными FK:
- политика сохранения creator attribution для Task.creator_id;
- политика удаления/архивации Organization и глобальной User;
- production-версия PostgreSQL и повторный preflight на целевой базе;
- отсутствие реальных строк Activity/Comment в локальной БД на момент preflight — snapshot/backfill остаётся непроверенным на наполненных данных.

**Результат:** состав миграционной карты подтверждён; исходный код, Alembic migrations и база данных не изменялись. Обновлён только этот документ.
