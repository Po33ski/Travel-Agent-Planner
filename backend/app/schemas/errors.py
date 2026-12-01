"""Shape of every error the API returns (JSON body and the "error" event of a chat stream)."""

from typing import Any

from pydantic import BaseModel, Field

from app.core.errors import ErrorCode


class ErrorDetail(BaseModel):
    field: str | None = Field(None, description="Where the problem is, e.g. 'body.message'.")
    message: str
    type: str | None = None


class ErrorBody(BaseModel):
    code: ErrorCode = Field(description="Stable code; the front end translates it.")
    message: str = Field(description="English fallback text.")
    request_id: str | None = Field(None, description="Also in the server logs.")
    details: list[ErrorDetail] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


def build_error_body(
    code: ErrorCode,
    message: str,
    request_id: str | None,
    details: list[dict[str, Any]] | None = None,
) -> ErrorBody:
    return ErrorBody(
        code=code,
        message=message,
        request_id=request_id,
        details=[ErrorDetail(**detail) for detail in details] if details else None,
    )


# OpenAPI documentation of the error responses shared by the routes
COMMON_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "Not signed in, or the token is not valid."},
    422: {"model": ErrorResponse, "description": "The request is not valid."},
    500: {"model": ErrorResponse, "description": "Unexpected server error."},
    503: {"model": ErrorResponse, "description": "Azure services are not reachable."},
}
