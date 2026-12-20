class TaskNotFoundError(Exception):
    code = "task_not_found"
    message = "Задача не найдена."


class TaskMemberNotFoundError(Exception):
    code = "member_not_found"
    message = "Пользователь не является сотрудником организации."
