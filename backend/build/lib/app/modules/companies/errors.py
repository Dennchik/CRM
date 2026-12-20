class CompanyNotFoundError(Exception):
    code = "company_not_found"
    message = "Компания не найдена."
