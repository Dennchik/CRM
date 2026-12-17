class PlatformError(Exception):
    code = "platform_error"
    message = "Некорректный запрос."


class InvalidSortFieldError(PlatformError):
    code = "invalid_sort"
    message = "Недопустимое поле сортировки."
