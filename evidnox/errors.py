"""Exceptions mapped from the API's structured errors (docs/api.md §91):
branch on the class or `.code`, never on message text."""

from __future__ import annotations


class EvidnoxError(Exception):
    """Base for every API-reported error."""

    def __init__(self, message: str, *, code: str | None = None, status: int | None = None, request_id: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status
        self.request_id = request_id

    def __repr__(self) -> str:  # pragma: no cover - repr sugar
        return f"{type(self).__name__}(code={self.code!r}, status={self.status}, message={self.message!r})"


class AuthenticationError(EvidnoxError):
    """401 — missing/invalid/expired/revoked credential."""


class PermissionError_(EvidnoxError):
    """403 / UNAUTHORIZED_SCOPE — the credential lacks the scope or role."""


class NotFoundError(EvidnoxError):
    """404 — not found, or belongs to another organization (indistinguishable by design)."""


class ConflictError(EvidnoxError):
    """409 — CONFLICT / INVALID_EVIDENCE_STATE / TIMESTAMP_PENDING …"""


class ValidationError(EvidnoxError):
    """422 — invalid body/params or canonicalization failure."""


class PlanLimitError(EvidnoxError):
    """402 / PLAN_LIMIT_EXCEEDED — the billing-period evidence limit."""


class RateLimitedError(EvidnoxError):
    """429 — back off; `retry_after` seconds when the server said so."""

    def __init__(self, message: str, *, retry_after: float | None = None, **kw) -> None:  # type: ignore[no-untyped-def]
        super().__init__(message, **kw)
        self.retry_after = retry_after


class ServerError(EvidnoxError):
    """5xx — retry with backoff; report the request_id."""


_BY_STATUS: dict[int, type[EvidnoxError]] = {
    401: AuthenticationError,
    402: PlanLimitError,
    403: PermissionError_,
    404: NotFoundError,
    409: ConflictError,
    422: ValidationError,
    429: RateLimitedError,
}


def for_response(status: int, body: object, retry_after: float | None = None) -> EvidnoxError:
    code = message = request_id = None
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            code, message, request_id = err.get("code"), err.get("message"), err.get("request_id")
        elif isinstance(body.get("detail"), str):
            message = body["detail"]
        elif isinstance(body.get("detail"), list):
            message = "; ".join(str(d.get("msg", d)) for d in body["detail"] if isinstance(d, dict)) or "Validation failed"
            code = "VALIDATION_FAILED"
    message = message or f"HTTP {status}"
    cls = _BY_STATUS.get(status, ServerError if status >= 500 else EvidnoxError)
    if cls is RateLimitedError:
        return RateLimitedError(message, code=code or "RATE_LIMITED", status=status, request_id=request_id, retry_after=retry_after)
    return cls(message, code=code, status=status, request_id=request_id)
