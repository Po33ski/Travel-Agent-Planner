"""Server-Sent Events response that follows the event log of a turn.

The front end reads it with fetch() (not EventSource, which cannot send the Authorization header). Each event:
"id: <sequence>", "event: <type>", "data: <JSON>". A comment line every SSE_HEARTBEAT_SECONDS keeps proxies
(Container Apps ingress) from closing a quiet connection while the agents work or wait for an answer.
"""

from fastapi.responses import StreamingResponse

from app.services.conversation import TurnEventLog

SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    # nginx and similar proxies must not buffer the stream
    "X-Accel-Buffering": "no",
}

# OpenAPI documentation of the streaming endpoints
SSE_RESPONSE_DOC = {
    200: {
        "description": (
            "text/event-stream of the turn's events (turn_started, status, question, question_closed, panel, "
            "reply, error, done). 'done' is always the last one."
        ),
        # The data of each event; the schema is added to the components in app/main.py
        "content": {"text/event-stream": {"schema": {"$ref": "#/components/schemas/StreamEvent"}}},
    }
}


def sse_response(log: TurnEventLog, *, after: int, heartbeat_seconds: float) -> StreamingResponse:
    async def stream():
        async for item in log.follow(after, heartbeat_seconds):
            if item is None:
                yield ": keep-alive\n\n"
                continue
            sequence, event = item
            yield f"id: {sequence}\nevent: {event.type}\ndata: {event.model_dump_json()}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers=SSE_HEADERS)
