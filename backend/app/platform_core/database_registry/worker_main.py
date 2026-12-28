"""Standalone process entrypoint for the privileged Tenant Database Manager worker."""

import argparse
import asyncio
import os
import signal

from app.bootstrap.product_registry import register_builtin_products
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


async def _run(*, local: bool = False) -> None:
    settings = get_settings()
    if local:
        if settings.environment != "local":
            raise RuntimeError("Флаг --local разрешён только в локальном окружении.")
        settings = settings.model_copy(update={"tdm_worker_enabled": True})
    if not settings.core_database_url:
        raise RuntimeError("Изолированный TDM Worker требует CRYSTAL_CORE_DATABASE_URL.")
    if not settings.tdm_worker_enabled:
        raise RuntimeError("Для отдельного TDM Worker установите CRYSTAL_TDM_WORKER_ENABLED=true.")

    configure_logging(settings.log_level)
    register_builtin_products()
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="store_true", help="Локальный отдельный Worker")
    parser.add_argument(
        "--detach-console", action="store_true", help="Изоляция от dev-reloader Windows"
    )
    arguments = parser.parse_args()
    if arguments.detach_console:
        if not arguments.local:
            parser.error("--detach-console используется только с --local")
        if os.name == "nt":
            import ctypes

            # Перезапуск Uvicorn рассылает CTRL_C общей консоли.
            # Отдельный Worker должен продолжать задания при перезагрузке API.
            ctypes.windll.kernel32.FreeConsole()
    asyncio.run(_run(local=arguments.local))


if __name__ == "__main__":
    main()
