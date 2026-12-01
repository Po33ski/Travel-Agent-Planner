"""The user's long-term memory: the /memory and /forget commands of the console chat as endpoints, and the
decision on the memory proposal made at the end of a conversation.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.deps import ConversationsDep, MemoryDep, ProposalsDep
from app.auth.dependencies import CurrentUser
from app.core.errors import BadRequestError, ErrorCode
from app.schemas.errors import COMMON_ERROR_RESPONSES, ErrorResponse
from app.schemas.memory import (
    AcceptProposalRequest,
    AcceptProposalResponse,
    MemoryChangeResponse,
    MemoryOverview,
)

router = APIRouter(prefix="/memory", tags=["memory"], responses=COMMON_ERROR_RESPONSES)

_NOT_FOUND = {404: {"model": ErrorResponse, "description": "Not saved, or the proposal expired."}}


@router.get("", response_model=MemoryOverview, summary="Everything saved about the user (/memory)")
async def get_memory(user: CurrentUser, memory: MemoryDep) -> MemoryOverview:
    return await memory.overview(user.user_id)


@router.delete(
    "/trips/{trip_id}",
    response_model=MemoryChangeResponse,
    responses=_NOT_FOUND,
    summary="Delete one saved trip (/forget <n>)",
)
async def delete_trip(
    trip_id: uuid.UUID, user: CurrentUser, memory: MemoryDep, conversations: ConversationsDep
) -> MemoryChangeResponse:
    # A UUID: the profile item ("profile") can never be deleted through this endpoint
    await memory.delete_trip(user.user_id, str(trip_id))
    applies_later = await conversations.refresh_memory(user.user_id)
    return MemoryChangeResponse(deleted_items=1, applies_from_next_conversation=applies_later)


@router.delete(
    "/preferences",
    response_model=MemoryChangeResponse,
    summary="Delete the preferences; the saved trips stay (/forget profile)",
)
async def clear_preferences(user: CurrentUser, memory: MemoryDep, conversations: ConversationsDep) -> MemoryChangeResponse:
    await memory.clear_preferences(user.user_id)
    applies_later = await conversations.refresh_memory(user.user_id)
    return MemoryChangeResponse(applies_from_next_conversation=applies_later)


@router.delete(
    "",
    response_model=MemoryChangeResponse,
    responses={400: {"model": ErrorResponse, "description": "confirm=true is missing."}},
    summary="Delete everything saved about the user (/forget all)",
)
async def forget_all(
    user: CurrentUser,
    memory: MemoryDep,
    conversations: ConversationsDep,
    confirm: Annotated[bool, Query(description="Must be true; the UI asks the user first.")] = False,
) -> MemoryChangeResponse:
    if not confirm:
        raise BadRequestError(
            "Confirm that everything saved about you should be deleted.", code=ErrorCode.CONFIRMATION_REQUIRED
        )
    deleted = await memory.forget_all(user.user_id)
    # The turns of the open conversations are not saved either, and pending proposals are dropped
    conversations.forget_turns(user.user_id)
    applies_later = await conversations.refresh_memory(user.user_id)
    return MemoryChangeResponse(deleted_items=deleted, applies_from_next_conversation=applies_later)


@router.post(
    "/proposals/{proposal_id}/accept",
    response_model=AcceptProposalResponse,
    responses=_NOT_FOUND,
    summary="Save the memory proposal (all of it or the chosen trips)",
)
async def accept_proposal(
    proposal_id: uuid.UUID,
    body: AcceptProposalRequest,
    user: CurrentUser,
    memory: MemoryDep,
    proposals: ProposalsDep,
    conversations: ConversationsDep,
) -> AcceptProposalResponse:
    stored = proposals.get(proposal_id, user.user_id)
    proposal = stored.proposal
    trips = proposal.trips if body.trip_indexes is None else [
        trip for index, trip in enumerate(proposal.trips) if index in body.trip_indexes
    ]
    if body.trip_indexes is not None and len(trips) != len(body.trip_indexes):
        raise BadRequestError("A trip index is out of range.")

    profile_updates = proposal.profile_updates.model_dump() if body.include_profile else None
    has_profile = bool(profile_updates and any(profile_updates.values()))
    saved = await memory.save_proposal(
        user.user_id,
        profile_updates if has_profile else None,
        [trip.model_dump() for trip in trips],
        stored.service_conversation_id,
    )
    proposals.remove(proposal_id)
    applies_later = await conversations.refresh_memory(user.user_id)
    return AcceptProposalResponse(
        profile_updated=has_profile, saved_trips=saved, applies_from_next_conversation=applies_later
    )


@router.delete(
    "/proposals/{proposal_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_NOT_FOUND,
    summary="Reject the memory proposal (nothing is saved)",
)
async def reject_proposal(proposal_id: uuid.UUID, user: CurrentUser, proposals: ProposalsDep) -> Response:
    proposals.get(proposal_id, user.user_id)
    proposals.remove(proposal_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
