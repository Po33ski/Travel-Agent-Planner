"""Exception handlers: every error leaves the API as ErrorResponse JSON.

Unexpected exceptions are caught by RequestContextMiddleware (app/core/middleware.py), which sits inside the
CORS middleware, so the browser can read the error body and show it to the user.
"""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import AppError, ErrorCode
from app.core.request_context import get_request_id
from app.schemas.errors import ErrorResponse, build_error_body

logger = logging.getLogger(__name__)

_STATUS_CODES = {
    401: ErrorCode.AUTH_REQUIRED,
    403: ErrorCode.AUTH_FORBIDDEN,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    429: ErrorCode.RATE_LIMITED,
    503: ErrorCode.SERVICE_UNAVAILABLE,
}


def error_response(
    status_code: int,
    code: ErrorCode,
    message: str,
    *,
    details: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(error=build_error_body(code, message, get_request_id(), details))
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"), headers=headers)


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    log = logger.warning if exc.status_code >= 500 else logger.info
    log("%s %s -> %s %s: %s", request.method, request.url.path, exc.status_code, exc.code, exc.message)
    return error_response(exc.status_code, exc.code, exc.message, details=exc.details, headers=exc.headers)


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # The input values are not echoed back: they can be long or personal
    details = [
        {
            "field": ".".join(str(part) for part in error.get("loc", ())),
            "message": error.get("msg", "Invalid value."),
            "type": error.get("type"),
        }
        for error in exc.errors()
    ]
    return error_response(422, ErrorCode.VALIDATION_ERROR, "The request is not valid.", details=details)


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = _STATUS_CODES.get(exc.status_code, ErrorCode.HTTP_ERROR)
    message = exc.detail if isinstance(exc.detail, str) else "The request failed."
    return error_response(exc.status_code, code, message, headers=getattr(exc, "headers", None))


async def content_filter_handler(request: Request, exc: Exception) -> JSONResponse:
    """The content filter of a model deployment blocked the input (outside a chat stream, e.g. the memory extraction)."""
    return error_response(
        422,
        ErrorCode.CONTENT_FILTERED,
        "The request was blocked by the content safety policy. Please rephrase it.",
        details=content_filter_details(exc),
    )


async def cosmos_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Cosmos DB error on %s %s: %s", request.method, request.url.path, exc)
    return error_response(503, ErrorCode.MEMORY_UNAVAILABLE, "Your saved travel memory is not reachable right now.")


def content_filter_details(exc: Exception) -> list[dict[str, Any]] | None:
    """The categories that triggered the filter (as the console chat prints them), without the filtered text."""
    checks = getattr(exc, "content_filter_result", None) or {}
    triggered = [name for name, check in checks.items() if getattr(check, "filtered", False)]
    return [{"field": None, "message": name, "type": "content_filter"} for name in triggered] or None


def register_exception_handlers(app: FastAPI) -> None:
    from agent_framework.exceptions import ChatClientContentFilterException
    from azure.cosmos.exceptions import CosmosHttpResponseError

    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(ChatClientContentFilterException, content_filter_handler)
    app.add_exception_handler(CosmosHttpResponseError, cosmos_error_handler)
