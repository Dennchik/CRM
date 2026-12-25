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


class TaskTemplateNotFoundError(Exception):
    code = "task_template_not_found"
    message = "Шаблон задачи не найден."


class TaskTemplateNameTakenError(Exception):
    code = "task_template_name_taken"
    message = "Шаблон задачи с таким названием уже существует."


class TaskTagNotFoundError(Exception):
    code = "task_tag_not_found"
    message = "Такого тега у задачи нет."
