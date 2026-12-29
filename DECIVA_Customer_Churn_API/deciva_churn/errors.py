from __future__ import annotations


class ChurnError(Exception):
    """A problem the caller can act on. Messages never contain customer identifiers."""

    def __init__(self, code: str, message: str, status: int = 422, details: dict | None = None, retry_after: int | None = None):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status
        self.details, self.retry_after = details or {}, retry_after

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "details": self.details}
