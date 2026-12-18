class PipelineNotFoundError(Exception):
    code = "pipeline_not_found"
    message = "Воронка не найдена."


class StageNotFoundError(Exception):
    code = "stage_not_found"
    message = "Этап воронки не найден."


class DealNotFoundError(Exception):
    code = "deal_not_found"
    message = "Сделка не найдена."


class StageHasDealsError(Exception):
    code = "stage_has_deals"
    message = "На этапе есть сделки — сначала перенесите или удалите их."


class PipelineHasDealsError(Exception):
    code = "pipeline_has_deals"
    message = "В воронке есть сделки — удаление запрещено."


class DealMemberNotFoundError(Exception):
    code = "member_not_found"
    message = "Пользователь не является сотрудником организации."


class ParticipantNotFoundError(Exception):
    code = "participant_not_found"
    message = "Участник сделки не найден."


class ParticipantExistsError(Exception):
    code = "participant_exists"
    message = "Пользователь уже участвует в сделке."
