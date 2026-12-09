class AppError(Exception):
    code: str = "APP_ERROR"
    http_status: int = 400

    headers: dict[str, str] | None = None

    def __init__(self, message: str, code: str | None = None, headers: dict[str, str] | None = None):
        self.message = message
        if headers:
            self.headers = headers
        if code:
            self.code = code
        super().__init__(message)


class NotFoundError(AppError):
    code = "NOT_FOUND"
    http_status = 404


class ConflictError(AppError):
    code = "CONFLICT"
    http_status = 409


class ValidationAppError(AppError):
    code = "VALIDATION_ERROR"
    http_status = 422


class UnauthorizedError(AppError):
    code = "UNAUTHORIZED"
    http_status = 401


class ForbiddenError(AppError):
    code = "FORBIDDEN"
    http_status = 403


class RateLimitedError(AppError):
    code = "RATE_LIMITED"
    http_status = 429

    def __init__(self, message: str, retry_after: int | None = None, code: str | None = None):
        headers = {"Retry-After": str(max(1, retry_after))} if retry_after else None
        super().__init__(message, code=code, headers=headers)


class UpstreamError(AppError):
    """A dependency we call (for example the LLM provider) failed. Not the caller's fault."""

    code = "UPSTREAM_ERROR"
    http_status = 502
