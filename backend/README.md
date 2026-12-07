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

Перед запуском укажите корректный `CRYSTAL_DATABASE_URL` в `.env`. Целевая СУБД проекта — PostgreSQL 18.

## Запуск

```powershell
uvicorn app.main:app --reload
```

Проверки доступности:

- `GET /api/v1/health/live` — приложение запущено.
- `GET /api/v1/health/ready` — приложение и база данных готовы к работе.

## Миграции и проверки

```powershell
alembic upgrade head
pytest
ruff check .
ruff format --check .
mypy app
```

Первая миграция создаёт организации, пользователей и членство пользователей в организациях. Учётная запись пользователя глобальная, доступ к организации задаётся через членство.
