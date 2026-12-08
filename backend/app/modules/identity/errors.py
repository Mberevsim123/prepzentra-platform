"""Domain errors mapped to HTTP at the application boundary."""


class IdentityError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)
