"""The user's long-term memory (Cosmos DB) as the API shows it, and the memory proposals.

ProfileUpdates and TripMemory are the structured-output models of the memory extraction
(classes/memory_extraction_services.py), reused as they are, so the API and the extraction cannot drift apart.
"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from classes.memory_extraction_services import ProfileUpdates, TripMemory


class Preferences(BaseModel):
    """The preferences of the profile item (PROFILE_LIST_FIELDS / PROFILE_TEXT_FIELDS in user_memory_services.py)."""

    model_config = ConfigDict(extra="ignore")

    interests: list[str] = Field(default_factory=list)
    hotel_preferences: list[str] = Field(default_factory=list)
    dietary_needs: list[str] = Field(default_factory=list)
    avoid: list[str] = Field(default_factory=list)
    budget_level: str | None = None
    travel_party: str | None = None
    pace: str | None = None
    home_city: str | None = None
    citizenship: str | None = None
    language: str | None = None


class SavedTrip(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    city: str
    country: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    # From the dates and today's date, as in the concierge's note
    status: Literal["past", "upcoming", "unknown"]
    summary: str | None = None
    travel_party: str | None = None
    budget_level: str | None = None
    interests: list[str] = Field(default_factory=list)
    places_recommended: list[str] = Field(default_factory=list)
    hotels_recommended: list[str] = Field(default_factory=list)
    places_visited: list[str] = Field(default_factory=list)
    open_items: list[str] = Field(default_factory=list)
    created_at: datetime | None = None

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def _bad_date_to_none(cls, value):
        if not value:
            return None
        try:
            return date.fromisoformat(str(value))
        except ValueError:
            return None


class MemoryOverview(BaseModel):
    preferences: Preferences
    trips: list[SavedTrip] = Field(description="Newest first.")
    fine_tuning_chats: int = Field(description="Chats saved for fine-tuning (90 days).")
    max_trips_in_note: int = Field(description="How many of the newest trips the concierge gets.")


class MemoryChangeResponse(BaseModel):
    deleted_items: int | None = None
    # The concierge got the memory with the first message of an open conversation and keeps it until that
    # conversation ends: the change applies from the next one (as in the console chat)
    applies_from_next_conversation: bool


class MemoryProposalResponse(BaseModel):
    proposal_id: uuid.UUID
    conversation_id: uuid.UUID
    expires_at: datetime
    profile_updates: ProfileUpdates
    trips: list[TripMemory]


class AcceptProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    include_profile: bool = Field(True, description="Save the profile updates.")
    trip_indexes: list[int] | None = Field(
        None, max_length=50, description="Indexes of the trips to save; null saves all."
    )

    @field_validator("trip_indexes")
    @classmethod
    def _unique_non_negative(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if any(index < 0 for index in value):
            raise ValueError("Trip indexes start at 0.")
        return sorted(set(value))


class AcceptProposalResponse(BaseModel):
    profile_updated: bool
    saved_trips: int
    applies_from_next_conversation: bool
