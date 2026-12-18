from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import register_error_handlers
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import dispose_database
from app.core.logging import configure_logging

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Логирование и проверка обязательных настроек — при старте процесса,
    # а не при импорте модуля: импорт app.main в тестах не меняет глобальное
    # состояние логгеров и не требует полной конфигурации окружения.
    runtime_settings = get_settings()
    runtime_settings.ensure_runtime_config()
    configure_logging(runtime_settings.log_level)
    yield
    await dispose_database()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    debug=settings.debug,
    lifespan=lifespan,
)
app.include_router(api_router, prefix=settings.api_prefix)
register_error_handlers(app)


@app.get("/", include_in_schema=False)
async def root() -> dict[str, str]:
    return {"name": settings.app_name, "version": settings.app_version, "docs": "/docs"}
