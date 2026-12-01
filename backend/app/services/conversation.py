"""State of one web conversation with the concierge, and the middleware that report a turn to the browser.

One ConversationRuntime replaces the local variables of run_chat() in execution/concierge_agent.py: the agent
and its AgentSession (the service stores the history), the answered turns for the fine-tuning record and the
memory, the end of the last reply for the scope guard, and the subagents' questions and answers.

A turn runs as an asyncio task that writes its events into a TurnEventLog. The HTTP stream only reads that log,
so a dropped connection (a phone switching networks) does not stop the turn: the browser reconnects with the last
event ID it saw and gets the rest.
"""

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from agent_framework import FunctionInvocationContext, FunctionMiddleware
from pydantic import ValidationError

from app.schemas.chat import StatusEvent
from app.schemas.panels import PANEL_BUILDERS, HotelsPanel, WeatherPanel
from app.services.ask_user import QuestionBroker
from app.services.concierge_factory import SPECIALIST_BY_AGENT

logger = logging.getLogger(__name__)

# Panels kept per turn; more tool calls than this in one turn are only logged
MAX_PANELS_PER_TURN = 12

TurnStatus = Literal["running", "completed", "failed", "cancelled"]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TurnEventLog:
    """Append-only list of the events of one turn; any number of readers follow it."""

    def __init__(self) -> None:
        self._events: list[Any] = []
        self._closed = False
        self._condition = asyncio.Condition()

    @property
    def closed(self) -> bool:
        return self._closed

    async def publish(self, event: Any) -> None:
        async with self._condition:
            if self._closed:
                logger.debug("Event %s after the end of the turn dropped", getattr(event, "type", event))
                return
            self._events.append(event)
            self._condition.notify_all()

    async def close(self) -> None:
        async with self._condition:
            self._closed = True
            self._condition.notify_all()

    async def follow(self, after: int, heartbeat_seconds: float) -> AsyncIterator[tuple[int, Any] | None]:
        """Yield (sequence number, event) from sequence number after+1 on, and None as a keep-alive when nothing
        happened for heartbeat_seconds. Ends after the last event of a closed log.
        """
        position = max(0, after)
        while True:
            async with self._condition:
                if position >= len(self._events) and not self._closed:
                    try:
                        await asyncio.wait_for(self._condition.wait(), heartbeat_seconds)
                    except TimeoutError:
                        pass
                batch = self._events[position:]
                closed = self._closed
            if batch:
                for offset, event in enumerate(batch, start=position + 1):
                    yield offset, event
                position += len(batch)
            elif closed:
                return
            else:
                yield None


@dataclass
class Turn:
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    log: TurnEventLog = field(default_factory=TurnEventLog)
    task: asyncio.Task | None = None
    status: TurnStatus = "running"
    panels: list[WeatherPanel | HotelsPanel] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class ConversationRuntime:
    def __init__(
        self,
        *,
        user_id: str,
        memory_provider: Any,
        question_timeout_seconds: float,
        max_questions_per_message: int,
    ):
        from utils.agent_middleware import BlockedReplyMonitor, QuestionGuard

        self.id = uuid.uuid4()
        self.user_id = user_id
        self.created_at = utc_now()
        self.last_activity_at = self.created_at
        self.memory_provider = memory_provider
        # One monitor per conversation: a shared one would mix the replies of different users
        self.blocked_reply_monitor = BlockedReplyMonitor()
        # Also one per conversation: it counts the questions of the running turn
        self.question_guard = QuestionGuard(max_questions_per_message)
        self.broker = QuestionBroker(question_timeout_seconds, self.emit)
        # The subagents' questions and the user's answers (filled by ask_user), for the memory extraction
        self.specialist_answers: list[dict] = []
        # Answered turns (classes.memory_extraction_services.ChatTurn) for the fine-tuning record and the memory
        self.turns: list[Any] = []
        self.last_reply: str | None = None
        self.agent: Any = None
        self.session: Any = None
        self.current_turn: Turn | None = None
        self.ended = False

    @property
    def busy(self) -> bool:
        return self.current_turn is not None and self.current_turn.status == "running"

    def touch(self) -> None:
        self.last_activity_at = utc_now()

    async def emit(self, event: Any) -> None:
        """Publish an event of the running turn (dropped when no turn runs)."""
        turn = self.current_turn
        if turn is not None:
            await turn.log.publish(event)

    async def add_panel(self, panel: WeatherPanel | HotelsPanel) -> None:
        from app.schemas.chat import PanelEvent

        turn = self.current_turn
        if turn is None:
            return
        if len(turn.panels) >= MAX_PANELS_PER_TURN:
            logger.warning("More than %s panels in one turn; panel dropped", MAX_PANELS_PER_TURN)
            return
        turn.panels.append(panel)
        await self.emit(PanelEvent(panel=panel))

    def add_warning(self, warning: str) -> None:
        turn = self.current_turn
        if turn is not None and warning not in turn.warnings:
            turn.warnings.append(warning)


# ------------------------------------------------------------------ middleware of one conversation


def tool_result_to_json(result: Any) -> Any:
    """The tool's return value from what the function middleware sees.

    FunctionTool.invoke() wraps a dict in text Content holding its JSON (checked with agent-framework 1.19).
    """
    if isinstance(result, dict):
        return result  # a tool with result_parser=SKIP_PARSING
    if isinstance(result, str):
        text = result
    elif isinstance(result, list):
        text = "".join(getattr(item, "text", None) or "" for item in result)
    else:
        text = getattr(result, "text", None) or ""
    return json.loads(text) if text else None


def _arguments_dict(arguments: Any) -> dict[str, Any]:
    if isinstance(arguments, Mapping):
        return dict(arguments)
    if hasattr(arguments, "model_dump"):
        return arguments.model_dump()
    return {}


class PanelCollector(FunctionMiddleware):
    """Function middleware of the subagents: turns weather and hotel tool results into validated side panels.

    Diagnostics never break a run: a result that does not validate is logged and reported as the warning
    PANEL_DATA_INVALID of the reply; the agent still gets the tool's result unchanged.
    """

    def __init__(self, runtime: ConversationRuntime):
        self.runtime = runtime

    async def process(self, context: FunctionInvocationContext, call_next) -> None:
        await call_next()

        builder = PANEL_BUILDERS.get(context.function.name)
        if builder is None:
            return
        try:
            panel = builder(_arguments_dict(context.arguments), tool_result_to_json(context.result))
        except (ValidationError, ValueError, TypeError) as error:
            logger.warning("Result of %s is not valid panel data: %s", context.function.name, error)
            self.runtime.add_warning("PANEL_DATA_INVALID")
            return
        if panel is not None:
            await self.runtime.add_panel(panel)


class DelegationTracker(FunctionMiddleware):
    """Function middleware of the concierge: a status event when it starts and ends a subagent call."""

    def __init__(self, runtime: ConversationRuntime):
        self.runtime = runtime

    async def process(self, context: FunctionInvocationContext, call_next) -> None:
        specialist = SPECIALIST_BY_AGENT.get(context.function.name)
        if specialist is None:
            await call_next()
            return
        await self.runtime.emit(StatusEvent(stage="specialist_started", specialist=specialist))
        try:
            await call_next()
        finally:
            await self.runtime.emit(StatusEvent(stage="specialist_finished", specialist=specialist))
