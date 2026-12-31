class DeliveryDeferred(Exception):
    """Временная недоступность продукта; ожидание не расходует бюджет ошибок."""

    def __init__(self, reason: str = "product_unavailable") -> None:
        self.reason = reason
        super().__init__(reason)
