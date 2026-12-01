"""ASGI middleware: request ID, security headers, one log line per request and the last-resort error handler.

Pure ASGI (not BaseHTTPMiddleware), so the chat streams (Server-Sent Events) pass through unbuffered.
"""

import logging
import time

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import ErrorCode
from app.core.exception_handlers import error_response
from app.core.request_context import REQUEST_ID_HEADER, new_request_id, request_id_var

logger = logging.getLogger("app.request")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-site",
}


class RequestContextMiddleware:
    """Gives every request an ID (X-Request-ID), adds security headers and turns an unexpected exception into a
    500 ErrorResponse. Added before CORSMiddleware, so it runs inside it and the error carries the CORS headers.
    """

    def __init__(self, app: ASGIApp, *, expose_error_details: bool = False):
        self.app = app
        self.expose_error_details = expose_error_details

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = new_request_id(Headers(scope=scope).get(REQUEST_ID_HEADER))
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                headers.setdefault("Cache-Control", "no-store")
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        except Exception as error:
            logger.exception("Unhandled error on %s %s", scope.get("method"), scope.get("path"))
            if response_started:
                # A stream already started: nothing more can be sent on this response
                raise
            details = (
                [{"field": None, "message": type(error).__name__, "type": "exception"}]
                if self.expose_error_details
                else None
            )
            response = error_response(
                500, ErrorCode.INTERNAL_ERROR, "Something went wrong. Please try again.", details=details
            )
            await response(scope, receive, send_with_headers)
        finally:
            duration_ms = (time.perf_counter() - started) * 1000
            logger.info("%s %s -> %s (%.0f ms)", scope.get("method"), scope.get("path"), status_code, duration_ms)
            request_id_var.reset(token)
