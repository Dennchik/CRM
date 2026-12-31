# Отчёт отделения Product Registry в Platform Core

**Дата:** 28.12.2026  
**Результат:** глобальная часть Product Registry отделена от tenant-модуля; tenant lifecycle и состояние организаций оставлены в tenant-контуре.

## Что реализовано

- Глобальные contracts, manifests, registry, response DTO (Data Transfer Object — структура передачи данных между компонентами) и catalog service размещены в `backend/app/platform_core/product_registry/`.
- Регистрация встроенных CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами), Tasks и Warehouse вынесена в composition root `backend/app/bootstrap/product_registry.py`.
- Compatibility facades сохранены в `backend/app/modules/product_registry/`.
- Tenant ORM-модели (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) `TenantProductEntitlement`, `TenantProductInstallation`, `TenantProductConfiguration` и lifecycle service остаются в tenant-модуле: они хранят состояние конкретной организации и используют tenant AuditLog/Outbox.
- Глобальные ORM-таблицы (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) каталога не создавались: доверенный каталог остаётся code-backed на основе manifests. Новые миграции не требуются для этого разделения.
- Усилена атомарность регистрации: один Product Provider проверяется до изменения реестра; пакетная регистрация всех встроенных продуктов откатывает изменения реестра при любой ошибке регистрации или общей валидации.
- План уточнён: регистрация выполняется при импорте `app.main` до обработки запросов, а не внутри lifespan. Это соответствует текущему ASGI (Asynchronous Server Gateway Interface — интерфейс взаимодействия асинхронного сервера приложений) test harness, который использует `ASGITransport` без автоматического lifespan.

## Изменённые файлы

- `backend/app/platform_core/product_registry/registry.py` — предварительная проверка providers и атомарная пакетная регистрация.
- `backend/app/bootstrap/product_registry.py` — единый вызов пакетной регистрации CRM (Customer Relationship Management — система управления взаимоотношениями с клиентами), Tasks и Warehouse.
- `Instructions/№ 01 — План работ Crystal Platform — 2026-12-28.md` — уточнено фактическое время регистрации встроенных продуктов.

## Проверки и ограничения

- Выполнено чтение актуальных локальных исходников и статический разбор импортов/точек использования.
- Graphify использован для анализа зависимостей, callers и тестовых связей. Его индекс соответствует более раннему commit и не содержит новых путей `platform_core/product_registry`; поэтому Graphify не использовался как подтверждение актуальных изменений.
- Python, pytest, Ruff, mypy, compileall, npm (Node Package Manager — менеджер пакетов Node.js) и Vite не запускались. Runtime и тестовый результат после изменений не подтверждены.
- Основная БД и миграции не затрагивались.

## Оставшиеся задачи

- Полное разделение Platform Core DB (Database — база данных) и Tenant DB (Database — база данных), отдельных ORM (Object–Relational Mapping — технология сопоставления объектов программы с таблицами базы данных) metadata и migration domains относится к дальнейшей реализации TDM (Tenant Database Manager — менеджер баз данных организаций).
- Frontend navigation пока не формируется динамически из manifest и доступности продуктов.
- Общий пункт Platform Core в плане остаётся частично выполненным до завершения остальных границ Core/Tenant.
