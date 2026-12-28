"""Build tenant PostgreSQL URLs without persisting or logging credentials."""

from sqlalchemy.engine import URL

from app.platform_core.database_registry.models import (
    DatabaseCluster,
    TenantDatabasePlacement,
)
from app.platform_core.database_registry.ports import DatabaseCredentials


def build_tenant_database_url(
    cluster: DatabaseCluster,
    placement: TenantDatabasePlacement,
    credentials: DatabaseCredentials,
) -> URL:
    return URL.create(
        drivername="postgresql+asyncpg",
        username=credentials.username,
        password=credentials.password,
        host=cluster.host,
        port=cluster.port,
        database=placement.database_name,
        query={"ssl": cluster.ssl_mode},
    )
