class TaskNotFoundError(Exception):
    code = "task_not_found"
    message = "Задача не найдена."


class TaskMemberNotFoundError(Exception):
    code = "member_not_found"
    message = "Пользователь не является сотрудником организации."


class ProjectNameRequiredError(Exception):
    code = "project_name_required"
    message = "Название проекта не может быть пустым."


class TagNameInvalidError(Exception):
    code = "tag_name_invalid"
    message = "Название тега должно быть от 1 до 100 символов."


class TaskTagNotFoundError(Exception):
    code = "task_tag_not_found"
    message = "Такого тега у задачи нет."
