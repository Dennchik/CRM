import logging

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.database import check_core_database_connection, check_database_connection

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["Health"])


@router.get("/live", summary="Проверка доступности приложения")
async def liveness() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", summary="Проверка готовности приложения")
async def readiness() -> dict[str, str]:
    settings = get_settings()
    if settings.core_database_url:
        check_connection = check_core_database_connection
        database_status = "core_connected"
    else:
        if not settings.database_url:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "code": "database_not_configured",
                    "message": "Не настроено подключение к базе данных.",
                },
            )
        check_connection = check_database_connection
        database_status = "connected"

    try:
        await check_connection()
    except SQLAlchemyError:
        logger.exception("Проверка подключения к базе данных завершилась ошибкой.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "database_unavailable",
                "message": "База данных временно недоступна.",
            },
        ) from None

    return {"status": "ready", "database": database_status}
