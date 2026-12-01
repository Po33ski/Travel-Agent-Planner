"""The user's long-term memory for the API: UserMemoryStore (classes/user_memory_services.py) from async code.

The Cosmos DB client is synchronous, so every call runs in a worker thread. Every query stays inside the user's
partition (userId = oid from the validated token), so a user can only see and delete their own items.
"""

import asyncio
import logging
from datetime import date
from typing import Any

from pydantic import ValidationError

from app.auth.models import AuthenticatedUser
from app.core.errors import ErrorCode, NotFoundError
from app.schemas.memory import MemoryOverview, Preferences, SavedTrip

logger = logging.getLogger(__name__)

# Same as FINE_TUNING_SYSTEM_PROMPT in execution/concierge_agent.py: both chats write the same kind of example
FINE_TUNING_SYSTEM_PROMPT = (
    "You are a travel concierge. You plan trips with the user step by step using a travel guide, "
    "web search, weather forecasts and hotel search, you suggest the next steps, and you never invent facts."
)

_TRIP_STATUS = {"past trip": "past", "upcoming or ongoing trip": "upcoming", "dates unknown": "unknown"}


class MemoryService:
    def __init__(self, store: Any):
        self.store = store

    async def register(self, user: AuthenticatedUser) -> tuple[dict, bool]:
        """Load or create the profile and record the visit (UserMemoryStore.sign_in). Returns (profile, is_new)."""
        return await asyncio.to_thread(self.store.sign_in, user.to_signed_in_user(), user.primary_role)

    async def overview(self, user_id: str) -> MemoryOverview:
        def read() -> tuple[dict, list[dict], int]:
            return (
                self.store.get_preferences(user_id),
                self.store.list_trips(user_id),
                self.store.count_fine_tuning_records(user_id),
            )

        preferences, trips, chats = await asyncio.to_thread(read)
        return MemoryOverview(
            preferences=Preferences.model_validate(preferences or {}),
            trips=[trip for trip in (self._saved_trip(item) for item in trips) if trip is not None],
            fine_tuning_chats=chats,
            max_trips_in_note=self.store.max_trips_in_note,
        )

    @staticmethod
    def _saved_trip(item: dict) -> SavedTrip | None:
        from classes.user_memory_services import trip_status

        try:
            return SavedTrip.model_validate({**item, "status": _TRIP_STATUS[trip_status(item, date.today())]})
        except (ValidationError, KeyError) as error:
            # An item written by hand or by an older layout: it stays stored, the API leaves it out
            logger.warning("Trip item %s left out of the overview: %s", item.get("id"), error)
            return None

    async def delete_trip(self, user_id: str, trip_id: str) -> None:
        from azure.cosmos.exceptions import CosmosResourceNotFoundError

        try:
            await asyncio.to_thread(self.store.delete_trip, user_id, trip_id)
        except CosmosResourceNotFoundError:
            raise NotFoundError("This trip is not saved (any more).", code=ErrorCode.TRIP_NOT_FOUND)

    async def clear_preferences(self, user_id: str) -> None:
        await asyncio.to_thread(self.store.clear_preferences, user_id)

    async def forget_all(self, user_id: str) -> int:
        return await asyncio.to_thread(self.store.forget_all, user_id)

    async def get_preferences(self, user_id: str) -> dict:
        return await asyncio.to_thread(self.store.get_preferences, user_id)

    async def save_for_fine_tuning(self, user_id: str, turns: list[Any]) -> bool:
        """Save the chat as one multi-turn fine-tuning example (save_conversation() of the console chat)."""
        messages = [{"role": "system", "content": FINE_TUNING_SYSTEM_PROMPT}]
        for turn in turns:
            messages.append({"role": "user", "content": turn.user_message})
            messages.append({"role": "assistant", "content": turn.reply})
        try:
            await asyncio.to_thread(self.store.add_fine_tuning_record, user_id, messages)
            logger.info("Saved the chat (%s turn(s)) for fine-tuning", len(turns))
            return True
        except Exception as error:
            logger.error("Saving the chat for fine-tuning failed: %s", error)
            return False

    async def save_proposal(
        self,
        user_id: str,
        profile_updates: dict | None,
        trips: list[dict],
        conversation_id: str | None,
    ) -> int:
        """Save what the user accepted; returns the number of saved trips."""

        def save() -> int:
            if profile_updates:
                self.store.update_preferences(user_id, profile_updates)
            return self.store.add_trips(user_id, trips, conversation_id) if trips else 0

        return await asyncio.to_thread(save)
