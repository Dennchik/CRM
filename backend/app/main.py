import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import register_error_handlers
from app.api.v1.router import api_router
from app.bootstrap.product_registry import register_builtin_products
from app.core.config import get_settings
from app.core.database import (
    check_core_database_connection,
    dispose_core_database,
    dispose_database,
    get_core_session_factory,
    get_session_factory,
)
from app.core.logging import configure_logging
from app.modules.events.worker import run_worker
from app.platform_core.database_registry.runtime import (
    create_tenant_database_provisioning_handler,
    create_tenant_database_resolver,
)
from app.platform_core.database_registry.worker import run_tdm_worker

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Логирование и проверка обязательных настроек — при старте процесса,
    # а не при импорте модуля: импорт app.main в тестах не меняет глобальное
    # состояние логгеров и не требует полной конфигурации окружения.
    runtime_settings = get_settings()
    runtime_settings.ensure_runtime_config()
    configure_logging(runtime_settings.log_level)

    tenant_resolver = None
    if runtime_settings.core_database_url:
        if runtime_settings.event_worker_enabled:
            raise RuntimeError(
                "TDM routing cannot start while the Event Worker still targets the legacy "
                "shared database. Disable it until TDM-5 worker routing is implemented."
            )
        tenant_resolver = create_tenant_database_resolver(runtime_settings)
        app.state.tenant_database_resolver = tenant_resolver

    tdm_worker_stop: asyncio.Event | None = None
    tdm_worker_task: asyncio.Task[None] | None = None
    if runtime_settings.tdm_worker_enabled:
        if not runtime_settings.core_database_url:
            raise RuntimeError("TDM worker requires CRYSTAL_CORE_DATABASE_URL.")
        await check_core_database_connection()
        tdm_handler = create_tenant_database_provisioning_handler(runtime_settings)
        tdm_worker_stop = asyncio.Event()
        tdm_worker_task = asyncio.create_task(
            run_tdm_worker(
                tdm_worker_stop,
                get_core_session_factory(),
                tdm_handler,
                poll_interval_seconds=runtime_settings.tdm_worker_poll_interval_seconds,
                batch_size=runtime_settings.tdm_worker_batch_size,
                lease_seconds=runtime_settings.tdm_worker_lease_seconds,
                retry_base_seconds=runtime_settings.tdm_worker_retry_base_seconds,
                retry_max_seconds=runtime_settings.tdm_worker_retry_max_seconds,
            ),
            name="crystal-tdm-worker",
        )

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
        if tdm_worker_task is not None and tdm_worker_stop is not None:
            tdm_worker_stop.set()
            try:
                await asyncio.wait_for(
                    asyncio.shield(tdm_worker_task),
                    timeout=runtime_settings.event_worker_shutdown_timeout_seconds,
                )
            except TimeoutError:
                tdm_worker_task.cancel()
                await asyncio.gather(tdm_worker_task, return_exceptions=True)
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
