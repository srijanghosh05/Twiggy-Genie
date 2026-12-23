"""DomainError: raised by domain functions, turned into JSON by one handler in main.py.

REST routes and MCP tools both call the domain layer, so they share these codes.
"""

STATUS = {
    "INVALID_CREDENTIALS": 401,
    "EMAIL_TAKEN": 409,
    "NOT_FOUND": 404,
    "CONFIRMATION_INVALID": 404,
    "DIET": 422,
    "ALLERGEN": 422,
    "INVALID_QTY": 422,
    "INVALID_FILTER": 422,
    "CLOSED": 409,
    "CART_CONFLICT": 409,
    "CART_EMPTY": 409,
    "CONFIRMATION_USED": 409,
    "CART_CHANGED": 409,
    "HIGH_VALUE_CONFIRMATION_REQUIRED": 409,
    "CANNOT_CANCEL": 409,
    "CONFIRMATION_EXPIRED": 410,
}


class DomainError(Exception):
    def __init__(self, code: str, message: str, http_status: int | None = None):
        if code not in STATUS:
            raise ValueError(f"unknown error code {code!r}")
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status or STATUS[code]

    def to_dict(self) -> dict:
        return {"error": {"code": self.code, "message": self.message}}
