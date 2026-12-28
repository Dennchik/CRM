import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import register_error_handlers
from app.api.v1.router import api_router
from app.bootstrap.product_registry import register_builtin_products
from app.core.config import get_settings
from app.core.database import dispose_database, get_session_factory
from app.core.logging import configure_logging
from app.modules.events.worker import run_worker

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Логирование и проверка обязательных настроек — при старте процесса,
    # а не при импорте модуля: импорт app.main в тестах не меняет глобальное
    # состояние логгеров и не требует полной конфигурации окружения.
    runtime_settings = get_settings()
    runtime_settings.ensure_runtime_config()
    configure_logging(runtime_settings.log_level)

    worker_stop = asyncio.Event()
    worker_task: asyncio.Task[None] | None = None
    if runtime_settings.event_worker_enabled:
        worker_task = asyncio.create_task(
            run_worker(worker_stop, get_session_factory(), runtime_settings),
            name="crystal-event-worker",
        )
    try:
        yield
    finally:
        if worker_task is not None:
            worker_stop.set()
            try:
                await asyncio.wait_for(
                    asyncio.shield(worker_task),
                    timeout=runtime_settings.event_worker_shutdown_timeout_seconds,
                )
            except TimeoutError:
                worker_task.cancel()
                await asyncio.gather(worker_task, return_exceptions=True)
        await dispose_database()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    debug=settings.debug,
    lifespan=lifespan,
)
app.include_router(api_router, prefix=settings.api_prefix)
register_builtin_products()
register_error_handlers(app)


@app.get("/", include_in_schema=False)
async def root() -> dict[str, str]:
    return {"name": settings.app_name, "version": settings.app_version, "docs": "/docs"}
