
# Отчёт реализации Archive/Restore Crystal Platform — 2026-12-28

## 1. Итог

Реализован Archive/Restore для пяти текущих CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks-сущностей:

- Company
- Contact
- Lead
- Deal
- Task

Archive/Restore отделён от физического удаления. Архивирование не применяет delete policies отношений и не меняет typed FK (Foreign Key — внешний ключ, связывающий записи таблиц), ContactCompanyLink или generic relationships. Этап 4 остаётся открытым до публичного typed lifecycle history API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и правил retention/purge.

## 2. Утверждённый контракт

1. Архивирование задаёт archived_at и archived_by; объект сохраняет свой ID (Identifier — идентификатор объекта или записи) и доменные данные.
2. Архивный объект исключается из обычных списков. Параметр include_archived=true включает архивные записи в список вместе с активными.
3. Изменение основных полей и создание новых typed/generic relationships с архивным endpoint блокируются HTTP (Hypertext Transfer Protocol — протокол обмена запросами и ответами между клиентом и сервером) 409.
4. Существующие typed FK (Foreign Key — внешний ключ, связывающий записи таблиц), ContactCompanyLink и generic relationships сохраняются без detach, tombstone или удаления.
5. Provider previews показывают lifecycle_state=archived. После restore состояние снова active.
6. Restore снимает archived_at/archived_by; существующие отношения становятся доступны без повторного создания.
7. Archive/Restore идемпотентны. Повторный вызов не создаёт дублирующий audit event.
8. Архивирование и восстановление выполняются под row lock и в транзакции доменного сервиса.
9. Физическое удаление остаётся отдельной операцией и продолжает использовать RESTRICT, PRESERVE_TOMBSTONE и DETACH.

## 3. Backend

- Добавлен ArchivableMixin, применённый только к пяти указанным моделям.
- Добавлен общий helper entity_lifecycle.py для проверки активности объекта и атомарного изменения archive state.
- Добавлены archive/restore service methods и API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) endpoints для Company, Contact, Lead, Deal и Task.
- Добавлен include_archived в list services и API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами).
- Provider previews всех пяти типов возвращают archived lifecycle state.
- Новые FK-ссылки (Foreign Key — внешний ключ, связывающий записи таблиц) на архивные Company/Contact/Lead/Deal и ContactCompanyLink запрещены доменными валидаторами.
- Создание generic relationship с архивным source или target запрещено.
- Существующие отношения не изменяются и остаются видимыми с архивным preview.
- Audit event записывается в той же транзакции, что и изменение archive state.

## 4. Миграция 0027

Создана 0027_entity_archive_restore:

- archived_at и archived_by добавлены в companies, contacts, leads, deals и tasks;
- archived_by ссылается на users.id (Identifier — идентификатор объекта или записи) с ON DELETE SET NULL;
- добавлены индексы по tenant_id и archived_at;
- downgrade запрещён, если хотя бы в одной таблице есть архивные объекты.

Alembic head: 0027_entity_archive_restore.

Миграция и автоматическая очистка тестовой инфраструктуры выполнялись только в crystal_crm_test. Основная crystal_crm не проверялась, не очищалась и не изменялась.

## 5. Frontend

- Добавлен общий компонент ArchiveRestoreAction.
- Добавлены действия Archive/Restore на формах Company, Contact, Lead, Deal и Task.
- Добавлен переключатель включения архивных объектов на списках всех пяти сущностей.
- Архивные строки помечаются «В архиве».
- RelationshipPanel отображает архивное состояние counterpart и скрывает создание/удаление связей со стороны архивной карточки.
- Основная кнопка сохранения формы блокируется для архивного объекта.

Production build и визуальная проверка браузером не выполнялись; Vite не анализировался. Type-check и lint выполнены.

## 6. Проверки

- tests/test_entity_archive.py: 6 passed.
- tests/test_migrations.py: 5 passed.
- tests/test_relationships.py: 18 passed.
- Полный последовательный backend Pytest: **125 passed, 1 warning in 160.54s**.
- Ruff check: успешно.
- Ruff format --check: успешно.
- compileall: успешно.
- mypy: успешно, 89 source files.
- Frontend npm (Node Package Manager — менеджер пакетов Node.js) run type-check: успешно.
- Frontend npm (Node Package Manager — менеджер пакетов Node.js) run lint: 0 warnings, 0 errors.
- Alembic heads: 0027_entity_archive_restore (head).
- git diff --check: успешно.

Единственное предупреждение Pytest — StarletteDeprecationWarning об использовании httpx с starlette.testclient; на результат не повлияло.

## 7. Что остаётся в этапе 4

1. Публичный API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) чтения typed lifecycle history и отображение tombstones.
2. Retention/purge lifecycle events и relationship tombstones.
3. Правила безопасного восстановления физически удалённого endpoint и retention сроки.
4. Дополнительные тесты tenant isolation, rollback и конкурентных archive/restore операций.

До завершения этих задач не переходить к этапу 5 Outbox/Inbox.

## 8. Изменённые файлы

### Backend

- backend/app/core/entity_lifecycle.py
- backend/app/db (Database — база данных)/mixins.py
- backend/app/modules/companies/models.py
- backend/app/modules/companies/schemas.py
- backend/app/modules/companies/service.py
- backend/app/modules/contacts/models.py
- backend/app/modules/contacts/schemas.py
- backend/app/modules/contacts/service.py
- backend/app/modules/leads/models.py
- backend/app/modules/leads/schemas.py
- backend/app/modules/leads/service.py
- backend/app/modules/deals/models.py
- backend/app/modules/deals/schemas.py
- backend/app/modules/deals/service.py
- backend/app/modules/tasks/models.py
- backend/app/modules/tasks/schemas.py
- backend/app/modules/tasks/service.py
- backend/app/modules/relationships/providers.py
- backend/app/modules/relationships/service.py
- backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/companies.py
- backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/contacts.py
- backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/leads.py
- backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/deals.py
- backend/app/api (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами)/v1/endpoints/tasks.py
- backend/migrations/versions/0027_entity_archive_restore.py
- backend/tests/test_entity_archive.py
- backend/tests/test_migrations.py

### Frontend

- frontend/src/core/ArchiveRestoreAction.vue
- frontend/src/modules/companies/pages/CompaniesPage.vue
- frontend/src/modules/companies/pages/CompanyFormPage.vue
- frontend/src/modules/companies/types.ts (TypeScript — язык программирования с системой статических типов)
- frontend/src/modules/contacts/pages/ContactsPage.vue
- frontend/src/modules/contacts/pages/ContactFormPage.vue
- frontend/src/modules/contacts/types.ts (TypeScript — язык программирования с системой статических типов)
- frontend/src/modules/leads/pages/LeadsPage.vue
- frontend/src/modules/leads/pages/LeadFormPage.vue
- frontend/src/modules/leads/types.ts (TypeScript — язык программирования с системой статических типов)
- frontend/src/modules/deals/pages/DealsPage.vue
- frontend/src/modules/deals/pages/DealFormPage.vue
- frontend/src/modules/deals/types.ts (TypeScript — язык программирования с системой статических типов)
- frontend/src/modules/tasks/pages/TasksPage.vue
- frontend/src/modules/tasks/pages/TaskFormPage.vue
- frontend/src/modules/tasks/types.ts (TypeScript — язык программирования с системой статических типов)
- frontend/src/modules/relationships/components/RelationshipPanel.vue

### Документация

- README.md
- backend/README.md
- documentation/architecture.html (HyperText Markup Language — язык разметки веб-страниц)
- documentation/database-architecture.html (HyperText Markup Language — язык разметки веб-страниц)
- Instructions/Актуальные документы и план работ Crystal Platform.md
- Instructions/Архитектура ядра Crystal Platform.md
- Instructions/План реализации межпродуктовых связей Crystal Platform.md
- Instructions/Спецификация универсальных межпродуктовых связей Crystal Platform.md
- Instructions/Отчёт реализации Archive Restore Crystal Platform — 2026-12-28.md

Коммит не создавался. Существующие незакоммиченные изменения сохранены.
