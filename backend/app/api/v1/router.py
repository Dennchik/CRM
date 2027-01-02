from fastapi import APIRouter

from app.api.v1.endpoints.activities import activities_router, comments_router
from app.api.v1.endpoints.audit import router as audit_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.companies import router as companies_router
from app.api.v1.endpoints.contacts import router as contacts_router
from app.api.v1.endpoints.deals import router as deals_router
from app.api.v1.endpoints.health import router as health_router
from app.api.v1.endpoints.leads import router as leads_router
from app.api.v1.endpoints.list_views import router as list_views_router
from app.api.v1.endpoints.messenger import router as messenger_router
from app.api.v1.endpoints.messenger_channels import router as messenger_channels_router
from app.api.v1.endpoints.organizations import router as organizations_router
from app.api.v1.endpoints.pipelines import router as pipelines_router
from app.api.v1.endpoints.product_interactions import router as product_interactions_router
from app.api.v1.endpoints.product_interactions import task_rules_router, warehouse_rules_router
from app.api.v1.endpoints.product_interactions import (
    warehouse_router as warehouse_interactions_router,
)
from app.api.v1.endpoints.product_registry import router as product_registry_router
from app.api.v1.endpoints.relationships import router as relationships_router
from app.api.v1.endpoints.table_preferences import router as table_preferences_router
from app.api.v1.endpoints.task_projects import discussion_router as task_discussions_router
from app.api.v1.endpoints.task_projects import router as task_projects_router
from app.api.v1.endpoints.task_templates import router as task_templates_router
from app.api.v1.endpoints.task_timeline import router as task_timeline_router
from app.api.v1.endpoints.tasks import router as tasks_router
from app.api.v1.endpoints.tdm_admin import router as tdm_admin_router
from app.api.v1.endpoints.tdm_governance import router as tdm_governance_router
from app.api.v1.endpoints.warehouse import router as warehouse_router
from app.api.v1.endpoints.warehouse_stock import router as warehouse_stock_router
from app.api.v1.endpoints.workspace_discussions import router as workspace_discussions_router
from app.api.v1.endpoints.workspace_preferences import router as workspace_preferences_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(organizations_router)
api_router.include_router(product_registry_router)
api_router.include_router(product_interactions_router)
api_router.include_router(warehouse_interactions_router)
api_router.include_router(tdm_admin_router)
api_router.include_router(tdm_governance_router)
api_router.include_router(relationships_router)
api_router.include_router(audit_router)
api_router.include_router(companies_router)
api_router.include_router(contacts_router)
api_router.include_router(leads_router)
api_router.include_router(pipelines_router)
api_router.include_router(deals_router)
api_router.include_router(tasks_router)
api_router.include_router(task_timeline_router)
api_router.include_router(messenger_router)
api_router.include_router(messenger_channels_router)
api_router.include_router(task_projects_router)
api_router.include_router(task_discussions_router)
api_router.include_router(task_templates_router)
api_router.include_router(activities_router)
api_router.include_router(comments_router)
api_router.include_router(warehouse_router)
api_router.include_router(warehouse_stock_router)

api_router.include_router(table_preferences_router)
api_router.include_router(list_views_router)
api_router.include_router(workspace_preferences_router)
api_router.include_router(workspace_discussions_router)


api_router.include_router(task_rules_router)
api_router.include_router(warehouse_rules_router)
