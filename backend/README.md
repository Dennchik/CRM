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

Ошибки возвращаются в едином формате `{"error": {"code", "message"}}`.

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
