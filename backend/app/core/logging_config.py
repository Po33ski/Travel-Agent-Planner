"""Logging of the back end: one line per record with the request ID."""

import logging
import sys

from app.core.request_context import get_request_id

LOG_FORMAT = "%(asctime)s %(levelname)-7s [%(request_id)s] %(name)s: %(message)s"
HANDLER_NAME = "travel-planner-backend"


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id() or "-"
        return True


def setup_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler.addFilter(RequestIdFilter())
    handler.set_name(HANDLER_NAME)

    root = logging.getLogger()
    # Replace the handler of an earlier call (tests create the app more than once)
    for existing in list(root.handlers):
        if existing.get_name() == HANDLER_NAME:
            root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(level)

    # As in execution/concierge_agent.py: WARNING shows tool-loop problems of the agents
    logging.getLogger("agent_framework").setLevel(logging.WARNING)
    # The Azure SDKs log every HTTP request at INFO
    logging.getLogger("azure").setLevel(logging.WARNING)
    # uvicorn logs its own access lines; the middleware logs one line per request with the request ID
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
