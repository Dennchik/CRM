from app.core.errors import PlatformError


class ActivityNotFoundError(Exception):
    code = "activity_not_found"
    message = "Активность не найдена."


class CommentNotFoundError(Exception):
    code = "comment_not_found"
    message = "Комментарий не найден."


class CommentScopeError(PlatformError):
    code = "comment_scope_required"
    message = "Нужно указать ровно одну сущность для комментариев."
