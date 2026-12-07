# Backend Crystal CRM

Backend создаётся как модульный монолит на FastAPI.

## Локальная настройка

Требуется Python 3.12 или 3.13.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Перед запуском укажите корректный `CRYSTAL_DATABASE_URL` в `.env`. Целевая СУБД проекта — PostgreSQL 18. Для аутентификации задайте `CRYSTAL_SECRET_KEY` (случайная строка не короче 32 байт); срок действия токена задаётся `CRYSTAL_ACCESS_TOKEN_EXPIRE_MINUTES`.

## Запуск

```powershell
uvicorn app.main:app --reload
```

Проверки доступности:

- `GET /api/v1/health/live` — приложение запущено.
- `GET /api/v1/health/ready` — приложение и база данных готовы к работе.

Аутентификация и контекст организации:

- `POST /api/v1/auth/register` — регистрация организации и пользователя-владельца, возвращает JWT.
- `POST /api/v1/auth/login` — вход по email и паролю, возвращает JWT.
- `GET /api/v1/auth/me` — текущий пользователь и его членство (заголовок `Authorization: Bearer <token>`).
- `GET /api/v1/organizations/current` — организация подтверждённого контекста (дополнительно заголовок `X-Tenant-ID`; членство проверяется сервером).
- `GET /api/v1/audit/logs` — журнал аудита текущей организации (пагинация `limit`/`offset`); требуется право `audit.view`.

Роли и права (RBAC-минимум): `owner`, `admin`, `member` задаются в членстве; наборы прав описаны в `app/modules/identity_access/permissions.py`. Проверка прав централизована зависимостью `require_permission` поверх подтверждённого tenant-контекста; неизвестная роль не имеет прав.

Ошибки возвращаются в едином формате `{"error": {"code", "message"}}`.

Аудит и ограничение частоты:

- Значимые действия фиксируются в `audit_log` в той же транзакции, что и операция: `organization.registered`, `auth.login_success`, `auth.login_failure`.
- `POST /api/v1/auth/login` — не более 10 попыток за 5 минут с одного IP; `POST /api/v1/auth/register` — не более 5 за 5 минут. При превышении — 429 `rate_limited`. Лимитер хранит скользящие окна в памяти процесса (монолит с одним экземпляром); при горизонтальном масштабировании переносится в Redis.

## Миграции и проверки

```powershell
alembic upgrade head
pytest
ruff check .
ruff format --check .
mypy app
```

Первая миграция создаёт организации, пользователей и членство пользователей в организациях. Учётная запись пользователя глобальная, доступ к организации задаётся через членство.

Тесты используют реальную PostgreSQL: база `crystal_crm_test` на том же сервере (URL выводится из `CRYSTAL_DATABASE_URL` заменой имени базы; переопределяется переменной `CRYSTAL_TEST_DATABASE_URL`). Миграции применяются к тестовой базе автоматически; тесты покрывают аутентификацию, tenant-изоляцию, ограничения целостности и цикл миграций. CI-проверки настроены в `.github/workflows/ci.yml`.
