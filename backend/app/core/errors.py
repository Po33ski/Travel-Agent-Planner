"""Error codes and exceptions of the API.

Every error leaves the back end in one shape, as JSON ({"error": {...}}) or as an "error" event of a chat stream:
a stable `code` the front end translates (Polish / English) and shows for 5 seconds, an English `message` as a
fallback, and the `request_id` that is also in the logs. Internal details (exception texts, stack traces) never
reach the client, except the exception type when EXPOSE_ERROR_DETAILS is on in development.
"""

from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    # Request
    VALIDATION_ERROR = "VALIDATION_ERROR"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    RATE_LIMITED = "RATE_LIMITED"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    HTTP_ERROR = "HTTP_ERROR"
    # Sign-in
    AUTH_REQUIRED = "AUTH_REQUIRED"
    AUTH_INVALID_TOKEN = "AUTH_INVALID_TOKEN"
    AUTH_TOKEN_EXPIRED = "AUTH_TOKEN_EXPIRED"
    AUTH_INSUFFICIENT_SCOPE = "AUTH_INSUFFICIENT_SCOPE"
    AUTH_FORBIDDEN = "AUTH_FORBIDDEN"
    AUTH_NOT_CONFIGURED = "AUTH_NOT_CONFIGURED"
    AUTH_PROVIDER_UNAVAILABLE = "AUTH_PROVIDER_UNAVAILABLE"
    # Conversations
    CONVERSATION_NOT_FOUND = "CONVERSATION_NOT_FOUND"
    CONVERSATION_BUSY = "CONVERSATION_BUSY"
    CONVERSATION_LIMIT = "CONVERSATION_LIMIT"
    TURN_NOT_FOUND = "TURN_NOT_FOUND"
    TURN_CANCELLED = "TURN_CANCELLED"
    QUESTION_NOT_FOUND = "QUESTION_NOT_FOUND"
    # Agents
    CONTENT_FILTERED = "CONTENT_FILTERED"
    AGENT_REPLY_BLOCKED = "AGENT_REPLY_BLOCKED"
    AGENT_EMPTY_REPLY = "AGENT_EMPTY_REPLY"
    AGENT_INVALID_REPLY = "AGENT_INVALID_REPLY"
    AGENT_TIMEOUT = "AGENT_TIMEOUT"
    AGENT_FAILED = "AGENT_FAILED"
    # Memory
    PROPOSAL_NOT_FOUND = "PROPOSAL_NOT_FOUND"
    TRIP_NOT_FOUND = "TRIP_NOT_FOUND"
    MEMORY_UNAVAILABLE = "MEMORY_UNAVAILABLE"
    # Dictation (speech to text)
    SPEECH_NOT_CONFIGURED = "SPEECH_NOT_CONFIGURED"
    SPEECH_AUDIO_INVALID = "SPEECH_AUDIO_INVALID"
    SPEECH_AUDIO_TOO_LONG = "SPEECH_AUDIO_TOO_LONG"
    SPEECH_NO_MATCH = "SPEECH_NO_MATCH"
    SPEECH_BUSY = "SPEECH_BUSY"
    SPEECH_UNAVAILABLE = "SPEECH_UNAVAILABLE"
    # Server
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AppError(Exception):
    """Base class of the errors the API reports on purpose. Subclasses set the default status, code and message."""

    status_code: int = 500
    code: ErrorCode = ErrorCode.INTERNAL_ERROR
    message: str = "Something went wrong. Please try again."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: ErrorCode | None = None,
        status_code: int | None = None,
        details: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ):
        self.message = message or self.message
        self.code = code or self.code
        self.status_code = status_code or self.status_code
        self.details = details
        self.headers = headers
        super().__init__(self.message)


class BadRequestError(AppError):
    status_code = 400
    code = ErrorCode.VALIDATION_ERROR
    message = "The request is not valid."


class RequestValidationAppError(AppError):
    status_code = 422
    code = ErrorCode.VALIDATION_ERROR
    message = "The request is not valid."


class AuthenticationError(AppError):
    status_code = 401
    code = ErrorCode.AUTH_REQUIRED
    message = "Sign in to use the Travel Planner."

    def __init__(self, message: str | None = None, *, code: ErrorCode | None = None):
        # RFC 6750: a 401 of a bearer-protected API names the scheme and the problem
        error = "invalid_token" if code in (ErrorCode.AUTH_INVALID_TOKEN, ErrorCode.AUTH_TOKEN_EXPIRED) else None
        challenge = f'Bearer error="{error}"' if error else "Bearer"
        super().__init__(message, code=code, headers={"WWW-Authenticate": challenge})


class PermissionDeniedError(AppError):
    status_code = 403
    code = ErrorCode.AUTH_FORBIDDEN
    message = "You are not allowed to do this."


class NotFoundError(AppError):
    status_code = 404
    code = ErrorCode.NOT_FOUND
    message = "Not found."


class ConflictError(AppError):
    status_code = 409
    code = ErrorCode.CONVERSATION_BUSY
    message = "The request conflicts with the current state."


class RateLimitError(AppError):
    status_code = 429
    code = ErrorCode.RATE_LIMITED
    message = "Too many messages. Please wait a moment."

    def __init__(self, retry_after_seconds: int):
        super().__init__(headers={"Retry-After": str(max(1, retry_after_seconds))})
        self.retry_after_seconds = retry_after_seconds


class ServiceUnavailableError(AppError):
    status_code = 503
    code = ErrorCode.SERVICE_UNAVAILABLE
    message = "The service is temporarily unavailable. Please try again in a moment."


class AgentError(AppError):
    """The concierge (or the service behind it) did not give a usable reply."""

    status_code = 502
    code = ErrorCode.AGENT_FAILED
    message = "The travel concierge could not answer. Please try again."
