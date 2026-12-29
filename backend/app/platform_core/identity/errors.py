class IdentityError(Exception):
    """Базовая доменная ошибка Platform Core Identity."""

    code: str = "identity_error"
    message: str = "Ошибка операции с учётной записью."


class EmailAlreadyRegisteredError(IdentityError):
    code = "email_already_registered"
    message = "Пользователь с таким email уже зарегистрирован."


class OrganizationSlugTakenError(IdentityError):
    code = "organization_slug_taken"
    message = "Организация с таким slug уже существует."


class OrganizationNotFoundError(IdentityError):
    code = "organization_not_found"
    message = "Организация не найдена или недоступна."


class OwnershipTransferConflictError(IdentityError):
    code = "ownership_transfer_conflict"
    message = (
        "Передача владения невозможна. Проверьте владельца и активное членство нового владельца."
    )


class InvalidCredentialsError(IdentityError):
    code = "invalid_credentials"
    message = "Неверный email или пароль."


class InactiveUserError(IdentityError):
    code = "user_inactive"
    message = "Учётная запись пользователя отключена."


class TenantAccessDeniedError(IdentityError):
    code = "tenant_access_denied"
    message = "Нет доступа к указанной организации."


class InvalidRefreshTokenError(IdentityError):
    code = "invalid_refresh"
    message = "Сессия недействительна или истекла. Войдите снова."


class MemberNotFoundError(Exception):
    """Пользователь не является активным сотрудником организации (404)."""

    code = "member_not_found"
    message = "Пользователь не является сотрудником организации."
