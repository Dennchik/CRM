import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import register_error_handlers
from app.api.v1.router import api_router
from app.bootstrap.product_registry import register_builtin_products
from app.core.config import get_settings
from app.core.database import (
    dispose_core_database,
    dispose_database,
    get_session_factory,
)
from app.core.logging import configure_logging
from app.modules.events.worker import run_worker
from app.platform_core.database_registry.runtime import create_tenant_database_resolver

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Логирование и проверка обязательных настроек — при старте процесса,
    # а не при импорте модуля: импорт app.main в тестах не меняет глобальное
    # состояние логгеров и не требует полной конфигурации окружения.
    runtime_settings = get_settings()
    runtime_settings.ensure_runtime_config()
    configure_logging(runtime_settings.log_level)

    if runtime_settings.tdm_worker_enabled:
        raise RuntimeError(
            "TDM Worker запускается отдельно: python -m "
            "app.platform_core.database_registry.worker_main. "
            "Отключите CRYSTAL_TDM_WORKER_ENABLED в API-процессе."
        )

    tenant_resolver = None
    if runtime_settings.core_database_url:
        if runtime_settings.event_worker_enabled:
            raise RuntimeError(
                "TDM routing cannot start while the Event Worker still targets the legacy "
                "shared database. Disable it until TDM-5 worker routing is implemented."
            )
        tenant_resolver = create_tenant_database_resolver(runtime_settings)
        app.state.tenant_database_resolver = tenant_resolver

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
        if tenant_resolver is not None:
            await tenant_resolver.dispose()
        await dispose_core_database()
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
