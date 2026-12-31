# Отчёт реализации этапа 8 Crystal Platform — 2026-12-28

## Результат

Этап 8 выполнен: универсальный механизм межпродуктовых отношений проверен на третьем продукте — тестовом WMS (Warehouse Management System — система управления складом)/складе.

Реализован изолированный тестовый provider с двумя типами объектов: `warehouse` и `product`. Он регистрирует собственный ProductManifest и четыре generic relationship definitions:

- `warehouse.warehouse_company` — Склад ↔ Компания;
- `warehouse.warehouse_deal` — Склад ↔ Сделка;
- `warehouse.warehouse_contact` — Склад ↔ Контакт;
- `warehouse.product_deal` — Товар ↔ Сделка.

Проверены регистрация provider и manifest, entitlement, установка и активация продукта, default deny для tenant policy, явное разрешение связей, provider capabilities, двустороннее чтение, создание и удаление generic relationships, archive/restore состояния endpoint, PRESERVE_TOMBSTONE при физическом удалении и восстановление связи после восстановления endpoint.

## Архитектурные границы

- WMS (Warehouse Management System — система управления складом) provider расположен в тестовом контуре и регистрируется только на время теста.
- После каждого теста WMS (Warehouse Management System — система управления складом) manifest и providers удаляются из runtime registry, поэтому тестовый продукт не влияет на остальные тесты.
- Provider не импортирует ORM-модели (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами) или Tasks и не обращается к их внутренним таблицам.
- WMS (Warehouse Management System — система управления складом) не добавлен в штатную регистрацию встроенных продуктов и не предоставляется организациям по умолчанию.
- Fixture-хранилище объектов существует только в процессе Pytest.
- Это прототип проверки provider-контракта, а не готовый WMS-продукт (Warehouse Management System — система управления складом): постоянные складские модели, API (Application Programming Interface — программный интерфейс для обмена данными и вызова операций между компонентами) складских операций, Frontend и production-регистрация не создавались.
- Отдельный Backend-контекст проверен внутри действующего модульного монолита. Отдельный процесс или микросервис не вводился.
- Новые миграции не создавались. Миграции тестовой инфраструктуры выполнялись штатной фикстурой только в `crystal_crm_test`; основная `crystal_crm` не затрагивалась.

## Изменённые файлы

### Созданы

- `backend/tests/support/__init__.py`
- `backend/tests/support/warehouse_provider.py`
- `backend/tests/test_warehouse_relationships.py`

### Обновлены

- `Instructions/Актуальные документы и план работ Crystal Platform.md` — этап 8 отмечен выполненным, зафиксированы границы прототипа и результаты проверок.
- `Instructions/Спецификация универсальных межпродуктовых связей Crystal Platform.md` — добавлен подтверждённый результат проверки независимого WMS (Warehouse Management System — система управления складом) provider.

## Проверки

| Проверка | Результат |
|---|---|
| `pytest tests/test_warehouse_relationships.py -q` | 7 passed |
| Полный Backend suite `pytest -q` | 155 passed, 1 warning in 263.63s |
| Ruff check новых тестовых файлов | Успешно |
| Ruff format --check новых тестовых файлов | Успешно |
| mypy для Relationship/Product Registry и WMS (Warehouse Management System — система управления складом) test provider | Success: no issues found in 17 source files |

Единственное предупреждение полного Backend suite — StarletteDeprecationWarning о связке httpx и starlette.testclient. Оно не относится к реализации WMS (Warehouse Management System — система управления складом) provider.

## Ограничения проверки

- Git отсутствует в PATH PowerShell-сессии, поэтому достоверно получить `git status` и `git diff` в рамках этапа не удалось.
- Коммит не создавался.
- Frontend, Vite и пользовательский интерфейс не изменялись.
- Новые миграции и изменения основной базы данных отсутствуют.

## Итоговый статус

**Этап 8 Crystal Platform завершён.** Общий Relationship Service подтвердил возможность подключения третьего продукта через отдельный trusted provider-контракт без прямого доступа к чужим ORM-моделям (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) и таблицам.

Следующий отдельный шаг — определить дальнейший объём развития WMS (Warehouse Management System — система управления складом): полноценный складской продукт или следующий архитектурный этап платформы. Этот выбор не входит в завершённый этап 8.
