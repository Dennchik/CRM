import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.errors import register_error_handlers
from app.api.v1.router import api_router
from app.bootstrap.product_events import register_product_event_consumers
from app.bootstrap.product_registry import register_builtin_products
from app.core.config import get_settings
from app.core.database import (
    dispose_core_database,
    dispose_database,
    get_core_session_factory,
    get_session_factory,
)
from app.core.logging import configure_logging
from app.modules.events.tenant_worker import run_tenant_worker
from app.modules.events.worker import run_worker
from app.platform_core.database_registry.maintenance import run_pool_maintenance
from app.platform_core.database_registry.runtime import create_tenant_database_resolver
from app.platform_core.events.worker import run_core_worker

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
        tenant_resolver = create_tenant_database_resolver(runtime_settings)
        app.state.tenant_database_resolver = tenant_resolver

    worker_stop = asyncio.Event()
    worker_tasks: list[asyncio.Task[None]] = []
    if tenant_resolver is not None:
        worker_tasks.append(
            asyncio.create_task(
                run_pool_maintenance(worker_stop, tenant_resolver, runtime_settings),
                name="crystal-tenant-pool-maintenance",
            )
        )
    if runtime_settings.event_worker_enabled:
        if tenant_resolver is not None:
            worker_tasks.append(
                asyncio.create_task(
                    run_core_worker(worker_stop, get_core_session_factory(), runtime_settings),
                    name="crystal-core-event-worker",
                )
            )
            worker_tasks.append(
                asyncio.create_task(
                    run_tenant_worker(
                        worker_stop, get_core_session_factory(), tenant_resolver, runtime_settings
                    ),
                    name="crystal-tenant-event-worker",
                )
            )
        else:
            worker_tasks.append(
                asyncio.create_task(
                    run_worker(worker_stop, get_session_factory(), runtime_settings),
                    name="crystal-event-worker",
                )
            )
    try:
        yield
    finally:
        if worker_tasks:
            worker_stop.set()
            try:
                await asyncio.wait_for(
                    asyncio.shield(asyncio.gather(*worker_tasks)),
                    timeout=runtime_settings.event_worker_shutdown_timeout_seconds,
                )
            except TimeoutError:
                for worker_task in worker_tasks:
                    worker_task.cancel()
                await asyncio.gather(*worker_tasks, return_exceptions=True)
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
register_product_event_consumers()
register_error_handlers(app)


@app.get("/", include_in_schema=False)
async def root() -> dict[str, str]:
    return {"name": settings.app_name, "version": settings.app_version, "docs": "/docs"}
