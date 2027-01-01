"""Единая точка импорта ORM-моделей для двух независимых metadata domains."""

from app.db.base import CoreBase, TenantBase

# Tenant DB owns product data, tenant audit, tenant events and tenant lifecycle.
from app.modules.activities import models as activities_models  # noqa: F401
from app.modules.audit import models as audit_models  # noqa: F401
from app.modules.companies import models as companies_models  # noqa: F401
from app.modules.contacts import models as contacts_models  # noqa: F401
from app.modules.deals import models as deals_models  # noqa: F401
from app.modules.events import models as events_models  # noqa: F401
from app.modules.identity_access import models as identity_access_models  # noqa: F401
from app.modules.leads import models as leads_models  # noqa: F401
from app.modules.product_registry import models as product_registry_models  # noqa: F401
from app.modules.relationships import models as relationships_models  # noqa: F401
from app.modules.tasks import models as tasks_models  # noqa: F401
from app.modules.tasks import project_models as project_timeline_models  # noqa: F401
from app.modules.messenger import models as messenger_models  # noqa: F401
from app.modules.tasks import timeline_models as task_timeline_models  # noqa: F401
from app.modules.warehouse import models as warehouse_models  # noqa: F401
from app.modules.warehouse import stock_models as warehouse_stock_models  # noqa: F401

# Platform Core owns global identity, audit and database registry state.
from app.platform_core.audit import models as platform_audit_models  # noqa: F401
from app.platform_core.database_registry import deletion_models  # noqa: F401
from app.platform_core.database_registry import models as database_registry_models  # noqa: F401
from app.platform_core.events import models as core_events_models  # noqa: F401
from app.platform_core.identity import models as identity_models  # noqa: F401
from app.platform_core.ui_preferences import models as ui_preferences_models  # noqa: F401

CORE_METADATA = CoreBase.metadata
TENANT_METADATA = TenantBase.metadata
