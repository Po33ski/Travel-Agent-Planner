"""Stand-ins for the Azure services: the tests run offline, call no model and cost nothing."""

import asyncio
import json
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

from agent_framework import (
    AgentSession,
    BaseChatClient,
    ChatResponse,
    ChatResponseUpdate,
    Content,
    FunctionInvocationLayer,
    Message,
    ResponseStream,
)
from agent_framework.exceptions import ChatClientContentFilterException
from azure.cosmos import exceptions as cosmos_exceptions

from classes.memory_extraction_services import MemoryProposal, ProfileUpdates, TripMemory
from classes.scope_guard_services import ScopeCheck
from classes.user_memory_services import NOTE_FIRST_LINE

REFUSAL = "I'm sorry, I can't help with that. I am only a travel-planning assistant."

HOTEL_RESULT = {
    "city": "Rome",
    "preferences": "quiet",
    "hotels": [
        {
            "name": "Hotel Quiet Garden",
            "rating": 4.6,
            "reviews_count": 812,
            "price_level": "moderate",
            "reviews": [{"rating": 5, "text": "Very quiet."}],
            "website": "https://quiet.example.com",
            "google_maps_url": "javascript:alert(1)",
        },
        {"name": "Hotel Busy Square", "rating": 3.9},
        {"name": "", "rating": 9},  # invalid: left out
    ],
}
WEATHER_RESULT = {
    "address": "Rome",
    "resolvedAddress": "Roma, Lazio, Italia",
    "timezone": "Europe/Rome",
    "days": [
        {"datetime": "2026-11-05", "tempmax": 19.2, "tempmin": 11.0, "precipprob": 20, "preciptype": None,
         "conditions": "Partially cloudy", "sunrise": "06:52", "sunset": "17:03"},
    ],
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class FakeMemoryStore:
    max_trips_in_note = 5

    def __init__(self) -> None:
        self.profiles: dict[str, dict] = {}
        self.trips: dict[str, list[dict]] = {}
        self.fine_tuning: dict[str, list[list[dict]]] = {}

    def sign_in(self, user, user_role=None):
        profile = self.profiles.get(user.user_id)
        is_new = profile is None
        profile = profile or {"id": "profile", "userId": user.user_id, "created_at": now_iso(), "preferences": {}}
        profile.update(displayName=user.name, username=user.username, userRole=user_role, last_seen=now_iso())
        self.profiles[user.user_id] = profile
        return profile, is_new

    def get_preferences(self, user_id):
        return (self.profiles.get(user_id) or {}).get("preferences", {})

    def update_preferences(self, user_id, updates):
        preferences = self.profiles.setdefault(user_id, {"preferences": {}}).setdefault("preferences", {})
        for name, value in updates.items():
            if value:
                preferences[name] = value

    def clear_preferences(self, user_id):
        self.profiles.setdefault(user_id, {})["preferences"] = {}

    def list_trips(self, user_id):
        return sorted(self.trips.get(user_id, []), key=lambda trip: trip["created_at"], reverse=True)

    def add_trips(self, user_id, trips, conversation_id=None):
        for trip in trips:
            self.trips.setdefault(user_id, []).append(
                {"id": str(uuid.uuid4()), "userId": user_id, "type": "trip", **trip, "created_at": now_iso(),
                 "conversation_id": conversation_id}
            )
        return len(trips)

    def delete_trip(self, user_id, trip_id):
        trips = self.trips.get(user_id, [])
        if not any(trip["id"] == trip_id for trip in trips):
            raise cosmos_exceptions.CosmosResourceNotFoundError(status_code=404, message="not found")
        self.trips[user_id] = [trip for trip in trips if trip["id"] != trip_id]

    def add_fine_tuning_record(self, user_id, messages, variant="concierge"):
        self.fine_tuning.setdefault(user_id, []).append(messages)

    def count_fine_tuning_records(self, user_id):
        return len(self.fine_tuning.get(user_id, []))

    def forget_all(self, user_id):
        deleted = (1 if user_id in self.profiles else 0) + len(self.trips.get(user_id, [])) + self.count_fine_tuning_records(user_id)
        self.profiles.pop(user_id, None)
        self.trips.pop(user_id, None)
        self.fine_tuning.pop(user_id, None)
        return deleted

    def build_travel_history_note(self, user_id, today=None):
        trips = self.list_trips(user_id)
        preferences = self.get_preferences(user_id)
        if not trips and not preferences:
            return None
        return f"{NOTE_FIRST_LINE}\nProfile: {preferences}\n" + "\n".join(f"- {trip.get('city')}" for trip in trips)


class FakeScopeGuard:
    refusal = REFUSAL

    def __init__(self) -> None:
        self.previous_replies: list[str | None] = []

    async def check(self, user_message, previous_reply=None):
        self.previous_replies.append(previous_reply)
        if "python" in user_message.lower():
            return ScopeCheck(in_scope=False, reason="Programming request.")
        return ScopeCheck(in_scope=True, reason="Travel request.")


class FakeMemoryExtractor:
    def __init__(self) -> None:
        self.calls: list[tuple[list, dict]] = []

    async def extract(self, turns, current_preferences):
        self.calls.append((turns, current_preferences))
        if any("nothing to remember" in turn.user_message for turn in turns):
            return MemoryProposal(
                profile_updates=ProfileUpdates(interests=[], hotel_preferences=[], dietary_needs=[], avoid=[],
                                               budget_level=None, travel_party=None, pace=None, home_city=None,
                                               citizenship=None, language=None),
                trips=[],
            )
        return MemoryProposal(
            profile_updates=ProfileUpdates(interests=["museums"], hotel_preferences=["quiet hotel"], dietary_needs=[],
                                           avoid=[], budget_level="medium", travel_party=None, pace=None,
                                           home_city=None, citizenship="Polish", language="Polish"),
            trips=[
                TripMemory(city="Rome", country="Italy", start_date="2026-11-10", end_date="2026-11-13",
                           travel_party=None, budget_level="medium", interests=["museums"],
                           places_recommended=["Colosseum"], hotels_recommended=["Hotel Quiet Garden"],
                           places_visited=[], open_items=["book the hotel"], summary="Three days in Rome."),
                TripMemory(city="Florence", country="Italy", start_date=None, end_date=None, travel_party=None,
                           budget_level=None, interests=[], places_recommended=[], hotels_recommended=[],
                           places_visited=[], open_items=[], summary="A day trip."),
            ],
        )


class ScriptedClient(FunctionInvocationLayer, BaseChatClient):
    """Each model call returns the next step of the script: a list of (tool, arguments) calls, or a text."""

    def __init__(self, *steps):
        super().__init__()
        self.steps = list(steps)
        self.tool_results = []

    def _inner_get_response(self, *, messages, stream, options, **kwargs):
        self.tool_results += [
            content.result for message in messages for content in message.contents if content.type == "function_result"
        ]
        step = self.steps.pop(0)
        contents = (
            [Content.from_text(step)]
            if isinstance(step, str)
            else [
                Content.from_function_call(call_id=f"call_{len(self.steps)}_{index}", name=name, arguments=json.dumps(args))
                for index, (name, args) in enumerate(step)
            ]
        )
        if stream:

            async def updates():
                yield ChatResponseUpdate(role="assistant", contents=contents)

            return ResponseStream(updates(), finalizer=lambda items: ChatResponse.from_updates(items))

        async def respond():
            return ChatResponse(messages=[Message("assistant", contents)])

        return respond()


class FakeAgent:
    """Behaves by keywords in the message, so each test can pick a scenario."""

    name = "conciergeAgent"

    def __init__(self, hooks, memory_provider) -> None:
        self.hooks = hooks
        self.memory_provider = memory_provider
        self.messages: list[str] = []
        # Memory notes the provider added (as a user message with the first message)
        self.notes: list = []

    def create_session(self):
        session = AgentSession()
        session.service_session_id = f"conv_{uuid.uuid4().hex[:8]}"
        return session

    async def _call_tool(self, name: str, arguments: dict, result: dict) -> None:
        """Run a tool result through the conversation's subagent middleware, as the framework would."""
        context = SimpleNamespace(
            function=SimpleNamespace(name=name),
            arguments=arguments,
            result=[Content.from_text(json.dumps(result))],
        )

        async def call_next():
            return None

        for middleware in self.hooks.subagent_middleware:
            await middleware.process(context, call_next)

    async def run(self, text, session=None):
        """Calls the memory provider around the reply, as the framework does with context providers."""
        state = session.state.setdefault(self.memory_provider.source_id, {})
        context = SimpleNamespace(extend_messages=lambda source, messages: self.notes.extend(messages))
        await self.memory_provider.before_run(agent=self, session=session, context=context, state=state)
        response = await self._respond(text)
        await self.memory_provider.after_run(agent=self, session=session, context=context, state=state)
        return response

    async def _respond(self, text):
        message = text.split("\n\n", 1)[-1]
        self.messages.append(text)
        lowered = message.lower()
        if "slow" in lowered:
            await asyncio.sleep(30)
        if "boom" in lowered:
            raise RuntimeError("secret internal detail")
        if "filtered" in lowered:
            raise ChatClientContentFilterException("blocked by the filter")
        if "empty" in lowered:
            return SimpleNamespace(text="   ", finish_reason="stop")
        if "refuse" in lowered:
            return SimpleNamespace(text=REFUSAL, finish_reason="stop")
        if "ask" in lowered:
            tool = self.hooks.ask_user_tool("hotel", "hotel")
            result = await tool.invoke(arguments={"question": "Quiet or central?"})
            answer = json.loads(result[0].text)
            return SimpleNamespace(text=f"Noted: {answer}", finish_reason="stop")
        if "hotels" in lowered:
            await self._call_tool("search_hotels_google_maps", {"city": "Rome"}, HOTEL_RESULT)
            await self._call_tool("get_forecast_weather", {"location": "Rome"}, WEATHER_RESULT)
            await self._call_tool("get_forecast_weather", {"location": "Rome"}, {"days": [{"datetime": "not a date"}]})
            return SimpleNamespace(text="I recommend Hotel Quiet Garden near the Colosseum.", finish_reason="stop")
        return SimpleNamespace(text=f"Here is a plan for: {message}", finish_reason="stop")


class FakeConciergeFactory:
    def __init__(self) -> None:
        self.agents: list[FakeAgent] = []

    def create(self, hooks, memory_provider):
        agent = FakeAgent(hooks, memory_provider)
        self.agents.append(agent)
        return agent


def evaluation_config() -> dict[str, Any]:
    return {
        "cosmos": {"memory_ttl_seconds": 100, "fine_tuning_ttl_seconds": 100},
        "concierge_memory": {"max_trips_in_note": 5, "max_items_per_list": 10},
        "scope_guard": {"refusal": REFUSAL},
        "specialist_questions": {"max_per_message": 3},
        "observability": {"enabled": False, "service_names": {}},
        "evaluation": {"max_answer_words": {"concierge": 500}},
    }


class FakeSpeechToText:
    """Stand-in for classes.speech_to_text_services.SpeechToTextService: checks the WAV like the real service,
    then answers with `text` (or raises `error`), without calling Azure.
    """

    def __init__(self, text: str = "Chcę pojechać do Lizbony w maju.", error: Exception | None = None,
                 delay_seconds: float = 0.0) -> None:
        self.text = text
        self.error = error
        self.delay_seconds = delay_seconds
        self.calls: list[tuple[int, str]] = []

    def transcribe(self, audio: bytes, locale: str):
        import time

        from classes.speech_to_text_services import Transcription, inspect_wav

        self.calls.append((len(audio), locale))
        duration = inspect_wav(audio)
        if self.delay_seconds:
            time.sleep(self.delay_seconds)
        if self.error is not None:
            raise self.error
        return Transcription(text=self.text, locale=locale, duration_seconds=round(duration, 2))


def make_wav(seconds: float = 1.0, *, rate: int = 16000, channels: int = 1, width: int = 2) -> bytes:
    """A WAV file of silence in the given format (the tests check the format, not the sound)."""
    import io
    import wave

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(width)
        writer.setframerate(rate)
        writer.writeframes(b"\x00" * int(seconds * rate) * channels * width)
    return buffer.getvalue()
