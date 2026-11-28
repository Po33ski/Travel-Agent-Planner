"""Requests, responses and stream events of the chat with the concierge."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.errors import ErrorBody
from app.schemas.memory import MemoryProposalResponse
from app.schemas.panels import Panel

# Control characters other than tab and newline are removed from what the user types and from the replies
CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# The four subagents, as the front end names them (translated there)
Specialist = Literal["guide", "web", "weather", "hotel"]


def clean_text(value: str) -> str:
    return CONTROL_CHARACTERS.sub("", value).strip()


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SendMessageRequest(_StrictModel):
    # The hard limit here; the configured one (MAX_MESSAGE_CHARS) is checked by the route
    message: str = Field(min_length=1, max_length=20000, description="The user's message, as typed.")

    @field_validator("message")
    @classmethod
    def _clean(cls, value: str) -> str:
        value = clean_text(value)
        if not value:
            raise ValueError("The message is empty.")
        return value


class AnswerQuestionRequest(_StrictModel):
    answer: str | None = Field(
        None, max_length=10000, description="The answer; empty or null skips the question, as Enter in the console."
    )

    @field_validator("answer")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return clean_text(value) or None


class PendingQuestion(BaseModel):
    question_id: str
    specialist: Specialist
    question: str
    expires_at: datetime


class ConversationCreatedResponse(BaseModel):
    conversation_id: uuid.UUID
    created_at: datetime
    # True when the concierge gets the user's saved preferences and trips with the first message
    memory_loaded: bool


class ConversationStatusResponse(BaseModel):
    conversation_id: uuid.UUID
    created_at: datetime
    last_activity_at: datetime
    turns: int = Field(description="Answered turns that will be saved at the end.")
    busy: bool
    current_turn_id: uuid.UUID | None
    pending_questions: list[PendingQuestion]


class EndConversationResponse(BaseModel):
    conversation_id: uuid.UUID
    turns: int
    saved_for_fine_tuning: bool
    memory_extraction_failed: bool
    # None when there was nothing new to remember; the user accepts or rejects it in the UI
    proposal: MemoryProposalResponse | None


# ------------------------------------------------------------------ stream events (Server-Sent Events)
# One event per SSE message: "event: <type>", "id: <sequence>", "data: <JSON of the model>".


class TurnStartedEvent(BaseModel):
    type: Literal["turn_started"] = "turn_started"
    conversation_id: uuid.UUID
    turn_id: uuid.UUID


class StatusEvent(BaseModel):
    type: Literal["status"] = "status"
    stage: Literal["scope_check", "thinking", "specialist_started", "specialist_finished"]
    specialist: Specialist | None = None


class QuestionEvent(BaseModel):
    """A subagent asks the user (ask_user). Answer with POST .../questions/{question_id}/answer."""

    type: Literal["question"] = "question"
    question_id: str
    specialist: Specialist
    question: str
    expires_at: datetime


class QuestionClosedEvent(BaseModel):
    type: Literal["question_closed"] = "question_closed"
    question_id: str
    reason: Literal["answered", "skipped", "expired", "cancelled"]


class PanelEvent(BaseModel):
    """Weather or hotel data as soon as a tool returned it (before the reply)."""

    type: Literal["panel"] = "panel"
    panel: Panel


class ReplyEvent(BaseModel):
    type: Literal["reply"] = "reply"
    turn_id: uuid.UUID
    # out_of_scope: the scope guard (or the concierge) refused the message; the front end shows its own text
    kind: Literal["answer", "out_of_scope"]
    text: str
    # All panels of the turn, hotels named in the reply marked "recommended"
    panels: list[Panel] = Field(default_factory=list)
    # Non-fatal findings of the reply validation, e.g. WORD_LIMIT_EXCEEDED, PANEL_DATA_INVALID
    warnings: list[str] = Field(default_factory=list)


class ErrorEvent(BaseModel):
    """The turn failed; the front end shows the error for 5 seconds."""

    type: Literal["error"] = "error"
    error: ErrorBody


class DoneEvent(BaseModel):
    """Always the last event of a turn."""

    type: Literal["done"] = "done"
    turn_id: uuid.UUID
    status: Literal["completed", "failed", "cancelled"]


StreamEvent = Annotated[
    TurnStartedEvent
    | StatusEvent
    | QuestionEvent
    | QuestionClosedEvent
    | PanelEvent
    | ReplyEvent
    | ErrorEvent
    | DoneEvent,
    Field(discriminator="type"),
]
