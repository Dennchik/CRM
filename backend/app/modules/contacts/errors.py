class ContactNotFoundError(Exception):
    code = "contact_not_found"
    message = "Контакт не найден."


class ContactLinkNotFoundError(Exception):
    code = "contact_link_not_found"
    message = "Связь контакта с компанией не найдена."


class ContactLinkExistsError(Exception):
    code = "contact_link_exists"
    message = "Контакт уже связан с этой компанией."
