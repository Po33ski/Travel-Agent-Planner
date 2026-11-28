"""Request ID of the current request, for the logs and the error responses.

A context variable: asyncio copies it into the tasks a request starts (the chat turn), so the logs of a turn
keep the request ID of the message that started it.
"""

import re
import uuid
from contextvars import ContextVar

REQUEST_ID_HEADER = "X-Request-ID"
# An ID sent by the client (or a proxy) is kept only when it is short and plain
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


def get_request_id() -> str | None:
    return request_id_var.get()


def new_request_id(incoming: str | None) -> str:
    if incoming and _VALID_REQUEST_ID.match(incoming):
        return incoming
    return uuid.uuid4().hex
