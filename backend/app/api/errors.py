import logging

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.errors import PlatformError
from app.modules.activities.errors import ActivityNotFoundError, CommentNotFoundError
from app.modules.companies.errors import CompanyNotFoundError
from app.modules.contacts.errors import (
    ContactLinkExistsError,
    ContactLinkNotFoundError,
    ContactNotFoundError,
)
from app.modules.deals.errors import (
    DealNotFoundError,
    ParticipantExistsError,
    ParticipantNotFoundError,
    PipelineHasDealsError,
    PipelineNotFoundError,
    StageHasDealsError,
    StageNotFoundError,
)
from app.modules.identity_access.errors import (
    EmailAlreadyRegisteredError,
    IdentityError,
    InactiveUserError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    MemberNotFoundError,
    OrganizationNotFoundError,
    OrganizationSlugTakenError,
    OwnershipTransferConflictError,
    TenantAccessDeniedError,
)
from app.modules.leads.errors import LeadNotFoundError
from app.modules.tasks.errors import (
    ProjectNameRequiredError,
    TagNameInvalidError,
    TaskNotFoundError,
    TaskTagNotFoundError,
    TaskTemplateNameTakenError,
    TaskTemplateNotFoundError,
)
from app.modules.warehouse.domain import StockError
from app.platform_core.database_registry.deletion_governance import DeletionGovernanceError

logger = logging.getLogger(__name__)

_DOMAIN_ERROR_STATUS: dict[type[IdentityError], int] = {
    EmailAlreadyRegisteredError: status.HTTP_409_CONFLICT,
    OrganizationSlugTakenError: status.HTTP_409_CONFLICT,
    OrganizationNotFoundError: status.HTTP_404_NOT_FOUND,
    OwnershipTransferConflictError: status.HTTP_409_CONFLICT,
    InvalidCredentialsError: status.HTTP_401_UNAUTHORIZED,
    InvalidRefreshTokenError: status.HTTP_401_UNAUTHORIZED,
    InactiveUserError: status.HTTP_403_FORBIDDEN,
    TenantAccessDeniedError: status.HTTP_403_FORBIDDEN,
}

_HTTP_ERROR_CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    429: "rate_limited",
    503: "service_unavailable",
}


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DeletionGovernanceError)
    async def deletion_governance_error_handler(
        request: Request, exc: DeletionGovernanceError,
    ) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, str(exc))

    @app.exception_handler(StockError)
    async def stock_error_handler(request: Request, exc: StockError) -> JSONResponse:
        code = 404 if exc.code == "stock_not_found" else 409
        return _error_response(code, exc.code, str(exc))

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail
        if isinstance(detail, dict) and "code" in detail and "message" in detail:
            return _error_response(exc.status_code, str(detail["code"]), str(detail["message"]))
        code = _HTTP_ERROR_CODES.get(exc.status_code, "http_error")
        return _error_response(exc.status_code, code, str(detail))

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(part) for part in error["loc"][1:]),
                "message": error["msg"],
            }
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Ошибка валидации запроса.",
                    "details": details,
                }
            },
        )

    @app.exception_handler(IdentityError)
    async def identity_error_handler(request: Request, exc: IdentityError) -> JSONResponse:
        status_code = _DOMAIN_ERROR_STATUS.get(type(exc), status.HTTP_400_BAD_REQUEST)
        return _error_response(status_code, exc.code, exc.message)

    @app.exception_handler(PlatformError)
    async def platform_error_handler(request: Request, exc: PlatformError) -> JSONResponse:
        return _error_response(status.HTTP_422_UNPROCESSABLE_CONTENT, exc.code, exc.message)

    @app.exception_handler(CompanyNotFoundError)
    async def company_not_found_handler(
        request: Request, exc: CompanyNotFoundError
    ) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(ContactNotFoundError)
    async def contact_not_found_handler(
        request: Request, exc: ContactNotFoundError
    ) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(ContactLinkNotFoundError)
    async def contact_link_not_found_handler(
        request: Request, exc: ContactLinkNotFoundError
    ) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(ContactLinkExistsError)
    async def contact_link_exists_handler(
        request: Request, exc: ContactLinkExistsError
    ) -> JSONResponse:
        return _error_response(status.HTTP_409_CONFLICT, exc.code, exc.message)

    @app.exception_handler(LeadNotFoundError)
    async def lead_not_found_handler(request: Request, exc: LeadNotFoundError) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(PipelineNotFoundError)
    async def pipeline_not_found_handler(
        request: Request, exc: PipelineNotFoundError
    ) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(StageNotFoundError)
    async def stage_not_found_handler(request: Request, exc: StageNotFoundError) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(DealNotFoundError)
    async def deal_not_found_handler(request: Request, exc: DealNotFoundError) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(StageHasDealsError)
    async def stage_has_deals_handler(request: Request, exc: StageHasDealsError) -> JSONResponse:
        return _error_response(status.HTTP_409_CONFLICT, exc.code, exc.message)

    @app.exception_handler(PipelineHasDealsError)
    async def pipeline_has_deals_handler(
        request: Request, exc: PipelineHasDealsError
    ) -> JSONResponse:
        return _error_response(status.HTTP_409_CONFLICT, exc.code, exc.message)

    @app.exception_handler(MemberNotFoundError)
    async def member_not_found_handler(request: Request, exc: MemberNotFoundError) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(ParticipantNotFoundError)
    async def participant_not_found_handler(
        request: Request, exc: ParticipantNotFoundError
    ) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(ParticipantExistsError)
    async def participant_exists_handler(
        request: Request, exc: ParticipantExistsError
    ) -> JSONResponse:
        return _error_response(status.HTTP_409_CONFLICT, exc.code, exc.message)

    @app.exception_handler(TaskNotFoundError)
    async def task_not_found_handler(request: Request, exc: TaskNotFoundError) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(ProjectNameRequiredError)
    async def project_name_required_handler(
        request: Request, exc: ProjectNameRequiredError
    ) -> JSONResponse:
        return _error_response(status.HTTP_422_UNPROCESSABLE_CONTENT, exc.code, exc.message)

    @app.exception_handler(TagNameInvalidError)
    async def tag_name_invalid_handler(request: Request, exc: TagNameInvalidError) -> JSONResponse:
        return _error_response(status.HTTP_422_UNPROCESSABLE_CONTENT, exc.code, exc.message)

    @app.exception_handler(TaskTagNotFoundError)
    async def task_tag_not_found_handler(
        request: Request, exc: TaskTagNotFoundError
    ) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(TaskTemplateNotFoundError)
    async def task_template_not_found_handler(
        request: Request, exc: TaskTemplateNotFoundError
    ) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(TaskTemplateNameTakenError)
    async def task_template_name_taken_handler(
        request: Request, exc: TaskTemplateNameTakenError
    ) -> JSONResponse:
        return _error_response(status.HTTP_409_CONFLICT, exc.code, exc.message)

    @app.exception_handler(ActivityNotFoundError)
    async def activity_not_found_handler(
        request: Request, exc: ActivityNotFoundError
    ) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(CommentNotFoundError)
    async def comment_not_found_handler(
        request: Request, exc: CommentNotFoundError
    ) -> JSONResponse:
        return _error_response(status.HTTP_404_NOT_FOUND, exc.code, exc.message)

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Необработанная ошибка сервера.")
        return _error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "internal_error",
            "Внутренняя ошибка сервера.",
        )
