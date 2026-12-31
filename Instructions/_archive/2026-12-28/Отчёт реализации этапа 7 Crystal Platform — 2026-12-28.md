# Отчёт реализации этапа 7 Crystal Platform — 2026-12-28

## 1. Итог

Этап 7 «Динамический каталог отношений в интерфейсе» реализован для текущих встроенных продуктов CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) и Tasks.

Существующая `RelationshipPanel` больше не привязана к фиксированной паре Task↔Deal. Она получает каталог совместимых отношений из API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) definitions для текущего Entity Reference, отображает typed/generic отношения и формирует действия на основании серверных capabilities, tenant policy и lifecycle state.

Панель подключена к карточкам Company, Contact, Lead, Deal и Task.

## 2. Реализованный контракт интерфейса

- Каталог отношений загружается через `GET /relationship-definitions` для текущего продукта, типа и идентификатора сущности.
- Каталог показывает определения typed и generic отношений.
- Typed-связи остаются read-only в универсальной панели: их изменение продолжает выполняться через поля карточек и специализированные продуктовые контракты. Дублирование typed FK (Foreign Key — внешний ключ, связывающий записи таблиц)/link-table в generic store не вводилось.
- Generic-связи можно создавать и удалять только при активных продуктах, включённой tenant policy и наличии прав управления обеими сторонами.
- Включение tenant policy доступно только пользователям с отдельным правом `relationship.policy_manage`.
- Подписи и направление берутся из definition, а не из условий для конкретной пары Task↔Deal.
- Контекстная навигация использует локальный allowlist `route_key`; произвольный URL (Uniform Resource Locator — адрес ресурса в сети) от Backend не исполняется.
- Выбор связанного объекта использует локальные EntitySelect adapters для поддерживаемых типов CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks.
- Сохранены lifecycle history, tombstone state, archive notice и доступное восстановление generic-связи.
- Существующие поля карточек, API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) и специализированное управление Contact↔Company через `ContactCompanyLink` сохранены.

## 3. Изменения Backend

В `RelationshipDefinitionResponse` добавлены actor-specific capabilities:

- `can_manage` — пользователь имеет общее право управления отношениями и оба endpoint providers разрешают управление для его роли;
- `can_manage_policy` — пользователь имеет право управления tenant policy.

Capabilities вычисляются Backend в контексте текущего пользователя. Frontend не дублирует правила RBAC (Role-Based Access Control — управление доступом на основе назначенных ролей) и provider permissions.

## 4. Изменённые файлы

### Backend

- `backend/app/modules/relationships/schemas.py`
- `backend/app/modules/relationships/service.py`
- `backend/tests/test_relationships.py`

### Frontend

- `frontend/src/modules/relationships/types.ts`
- `frontend/src/modules/relationships/components/RelationshipPanel.vue`
- `frontend/src/modules/companies/pages/CompanyFormPage.vue`
- `frontend/src/modules/contacts/pages/ContactFormPage.vue`
- `frontend/src/modules/leads/pages/LeadFormPage.vue`

Карточки Deal и Task уже содержали RelationshipPanel; их существующие подключения сохранены.

### Документация

- `Instructions/Актуальные документы и план работ Crystal Platform.md`
- `Instructions/План реализации межпродуктовых связей Crystal Platform.md`
- `documentation/architecture.html`

## 5. Проверки

- Backend `tests/test_relationships.py`: **21 passed**.
- Frontend `npm run type-check`: успешно.
- Frontend `npm run lint`: **0 warnings, 0 errors**.
- Frontend `npm run build`: успешно, 240 modules transformed.
- Backend Ruff check: успешно.
- Backend Ruff format --check: успешно, 3 файла проверены.
- Backend mypy для затронутых relationship schemas/service: успешно, 2 source files.

Production build сформирован в `backend/dist/`.

Известные build warnings:
- Vite предупреждает, что `backend/dist` расположен вне project root и не очищается автоматически;
- два существующих пути к `.eot` шрифтам не разрешились во время сборки и остаются для runtime resolution.

Полный Backend suite на этапе 7 не запускался. Миграции и базы данных не изменялись и не применялись.

## 6. Архитектурные границы

- Product Registry manifests остаются источником definitions.
- Runtime providers остаются доверенными реализациями из кода продуктов.
- Tenant policy и права на обе стороны проверяются Backend.
- Typed storage остаётся источником истины для фиксированных доменных связей.
- Generic store используется только для дополнительных отношений.
- WMS (Warehouse Management System — система управления складом) provider не создавался: его контрактная проверка относится к этапу 8.

## 7. Итоговый статус

**Этап 7 завершён для текущего набора CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)/Tasks providers.**

Следующий этап по утверждённому плану — этап 8: проверка расширяемости на третьем продукте через тестовый WMS (Warehouse Management System — система управления складом)/складской provider и сценарий CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами)↔WMS (Warehouse Management System — система управления складом).

Коммит не создавался.
