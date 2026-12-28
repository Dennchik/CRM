"""Standalone process entrypoint for the privileged Tenant Database Manager worker."""

import asyncio
import signal

from app.core.config import get_settings
from app.core.database import (
    check_core_database_connection,
    dispose_core_database,
    get_core_session_factory,
)
from app.core.logging import configure_logging
from app.platform_core.database_registry.runtime import (
    create_tenant_database_provisioning_handler,
)
from app.platform_core.database_registry.worker import run_tdm_worker


async def _run() -> None:
    settings = get_settings()
    if not settings.core_database_url:
        raise RuntimeError("Изолированный TDM Worker требует CRYSTAL_CORE_DATABASE_URL.")
    if not settings.tdm_worker_enabled:
        raise RuntimeError("Для отдельного TDM Worker установите CRYSTAL_TDM_WORKER_ENABLED=true.")

    configure_logging(settings.log_level)
    await check_core_database_connection()
    handler = create_tenant_database_provisioning_handler(settings)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for handled_signal in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(handled_signal, stop_event.set)
        except (NotImplementedError, RuntimeError):
            signal.signal(
                handled_signal,
                lambda *_: loop.call_soon_threadsafe(stop_event.set),
            )

    try:
        await run_tdm_worker(
            stop_event,
            get_core_session_factory(),
            handler,
            poll_interval_seconds=settings.tdm_worker_poll_interval_seconds,
            batch_size=settings.tdm_worker_batch_size,
            lease_seconds=settings.tdm_worker_lease_seconds,
            retry_base_seconds=settings.tdm_worker_retry_base_seconds,
            retry_max_seconds=settings.tdm_worker_retry_max_seconds,
        )
    finally:
        await dispose_core_database()


def main() -> None:
    asyncio.run(_run())


if __name__ == "__main__":
    main()
