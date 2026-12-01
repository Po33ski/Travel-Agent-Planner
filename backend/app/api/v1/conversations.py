"""The chat with the concierge.

1. POST /conversations                      open a conversation (loads the user's memory for the concierge)
2. POST /conversations/{id}/messages        send a message; the response is the stream of the turn's events
   GET  /conversations/{id}/turns/{turn}/events?after=N   reconnect to a running turn's stream
   POST /conversations/{id}/questions/{q}/answer          answer a subagent's question (event "question")
   POST /conversations/{id}/turns/{turn}/cancel           stop the running turn
3. POST /conversations/{id}/end             save it for fine-tuning and get the memory proposal
   DELETE /conversations/{id}               close it without saving anything

Errors before a turn starts (validation, busy, rate limit) are JSON error responses; errors during a turn are
"error" events of the stream. Both carry the same ErrorBody.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Path, Query, Response, status

from app.api.deps import ConversationsDep, SettingsDep
from app.api.sse import SSE_RESPONSE_DOC, sse_response
from app.auth.dependencies import CurrentUser
from app.core.errors import RequestValidationAppError
from app.schemas.chat import (
    AnswerQuestionRequest,
    ConversationCreatedResponse,
    ConversationStatusResponse,
    EndConversationResponse,
    SendMessageRequest,
)
from app.schemas.errors import COMMON_ERROR_RESPONSES, ErrorResponse
from app.schemas.memory import MemoryProposalResponse

router = APIRouter(prefix="/conversations", tags=["conversations"], responses=COMMON_ERROR_RESPONSES)

_NOT_FOUND = {404: {"model": ErrorResponse, "description": "The conversation, turn or question is not open."}}
_CONFLICT = {409: {"model": ErrorResponse, "description": "A turn is running, or too many open conversations."}}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ConversationCreatedResponse,
    responses=_CONFLICT,
    summary="Open a conversation with the concierge",
)
async def create_conversation(user: CurrentUser, conversations: ConversationsDep) -> ConversationCreatedResponse:
    runtime = await conversations.create(user)
    return ConversationCreatedResponse(
        conversation_id=runtime.id,
        created_at=runtime.created_at,
        memory_loaded=bool(runtime.memory_provider.note),
    )


@router.get(
    "/{conversation_id}",
    response_model=ConversationStatusResponse,
    responses=_NOT_FOUND,
    summary="State of a conversation (e.g. after a reload)",
)
async def get_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, conversations: ConversationsDep
) -> ConversationStatusResponse:
    runtime = conversations.get(conversation_id, user)
    return ConversationStatusResponse(
        conversation_id=runtime.id,
        created_at=runtime.created_at,
        last_activity_at=runtime.last_activity_at,
        turns=len(runtime.turns),
        busy=runtime.busy,
        current_turn_id=runtime.current_turn.id if runtime.current_turn else None,
        pending_questions=runtime.broker.pending(),
    )


@router.post(
    "/{conversation_id}/messages",
    responses={
        **SSE_RESPONSE_DOC,
        **_NOT_FOUND,
        **_CONFLICT,
        429: {"model": ErrorResponse, "description": "Too many messages per minute."},
    },
    summary="Send a message; streams the turn's events",
)
async def send_message(
    conversation_id: uuid.UUID,
    body: SendMessageRequest,
    user: CurrentUser,
    conversations: ConversationsDep,
    settings: SettingsDep,
):
    if len(body.message) > settings.max_message_chars:
        raise RequestValidationAppError(
            f"The message is longer than {settings.max_message_chars} characters.",
            details=[{"field": "body.message", "message": "Too long.", "type": "string_too_long"}],
        )
    runtime = conversations.get(conversation_id, user)
    turn = await conversations.start_turn(runtime, body.message)
    return sse_response(turn.log, after=0, heartbeat_seconds=settings.sse_heartbeat_seconds)


@router.get(
    "/{conversation_id}/turns/{turn_id}/events",
    responses={**SSE_RESPONSE_DOC, **_NOT_FOUND},
    summary="Reconnect to the stream of the current turn",
)
async def follow_turn(
    conversation_id: uuid.UUID,
    turn_id: uuid.UUID,
    user: CurrentUser,
    conversations: ConversationsDep,
    settings: SettingsDep,
    after: Annotated[int, Query(ge=0, description="Last event ID received; 0 replays the whole turn.")] = 0,
):
    runtime = conversations.get(conversation_id, user)
    turn = conversations.get_turn(runtime, turn_id)
    return sse_response(turn.log, after=after, heartbeat_seconds=settings.sse_heartbeat_seconds)


@router.post(
    "/{conversation_id}/turns/{turn_id}/cancel",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_NOT_FOUND,
    summary="Stop the running turn",
)
async def cancel_turn(
    conversation_id: uuid.UUID, turn_id: uuid.UUID, user: CurrentUser, conversations: ConversationsDep
) -> Response:
    runtime = conversations.get(conversation_id, user)
    conversations.cancel_turn(runtime, turn_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{conversation_id}/questions/{question_id}/answer",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_NOT_FOUND,
    summary="Answer (or skip) a subagent's question",
)
async def answer_question(
    conversation_id: uuid.UUID,
    question_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")],
    body: AnswerQuestionRequest,
    user: CurrentUser,
    conversations: ConversationsDep,
    settings: SettingsDep,
) -> Response:
    if body.answer and len(body.answer) > settings.max_answer_chars:
        raise RequestValidationAppError(
            f"The answer is longer than {settings.max_answer_chars} characters.",
            details=[{"field": "body.answer", "message": "Too long.", "type": "string_too_long"}],
        )
    runtime = conversations.get(conversation_id, user)
    runtime.broker.answer(question_id, body.answer)
    runtime.touch()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{conversation_id}/end",
    response_model=EndConversationResponse,
    responses={**_NOT_FOUND, **_CONFLICT},
    summary="End the conversation: save it and propose what to remember",
)
async def end_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, conversations: ConversationsDep
) -> EndConversationResponse:
    runtime = conversations.get(conversation_id, user)
    outcome = await conversations.end(runtime)
    proposal = None
    if outcome.proposal is not None:
        stored = outcome.proposal
        proposal = MemoryProposalResponse(
            proposal_id=stored.id,
            conversation_id=stored.conversation_id,
            expires_at=stored.expires_at,
            profile_updates=stored.proposal.profile_updates,
            trips=stored.proposal.trips,
        )
    return EndConversationResponse(
        conversation_id=runtime.id,
        turns=outcome.turns,
        saved_for_fine_tuning=outcome.saved_for_fine_tuning,
        memory_extraction_failed=outcome.memory_extraction_failed,
        proposal=proposal,
    )


@router.delete(
    "/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_NOT_FOUND,
    summary="Close the conversation without saving anything",
)
async def discard_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, conversations: ConversationsDep
) -> Response:
    runtime = conversations.get(conversation_id, user)
    await conversations.discard(runtime)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
