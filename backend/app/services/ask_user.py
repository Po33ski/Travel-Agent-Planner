"""ask_user for the web: a subagent's question goes to the browser and the subagent waits for the answer.

In the console chat ask_user calls input() in a worker thread (create_ask_user_tool in
classes/human_review_services.py). A child tool call cannot be paused and resumed through as_tool(), so the web
version keeps the same idea: the tool itself waits. It is async, so waiting blocks neither the event loop nor
the other subagents the concierge runs at the same time; each question has its own ID, so several can be open.
A question nobody answers within QUESTION_TIMEOUT_SECONDS is skipped, as Enter in the console.
"""

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.errors import ErrorCode, NotFoundError
from app.schemas.chat import PendingQuestion, QuestionClosedEvent, QuestionEvent, Specialist

logger = logging.getLogger(__name__)

# Questions longer than this are cut for the UI; the model's question normally is one sentence
MAX_QUESTION_CHARS = 2000

Emit = Callable[[Any], Awaitable[None]]


@dataclass
class _OpenQuestion:
    info: PendingQuestion
    future: asyncio.Future


class QuestionBroker:
    """The open questions of one conversation."""

    def __init__(self, timeout_seconds: float, emit: Emit):
        self.timeout_seconds = timeout_seconds
        self._emit = emit
        self._open: dict[str, _OpenQuestion] = {}

    def pending(self) -> list[PendingQuestion]:
        return [question.info for question in self._open.values()]

    async def ask(self, specialist: Specialist, question: str) -> str | None:
        """Send the question to the browser and wait for the answer; None when skipped, expired or cancelled."""
        question_id = uuid.uuid4().hex
        info = PendingQuestion(
            question_id=question_id,
            specialist=specialist,
            question=(question or "").strip()[:MAX_QUESTION_CHARS] or "?",
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=self.timeout_seconds),
        )
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self._open[question_id] = _OpenQuestion(info, future)
        await self._emit(QuestionEvent(**info.model_dump()))

        reason = "answered"
        try:
            answer = await asyncio.wait_for(asyncio.shield(future), timeout=self.timeout_seconds)
            if future.cancelled() or answer is None:
                reason = "skipped"
        except TimeoutError:
            answer, reason = None, "expired"
            logger.info("Question %s of the %s specialist expired", question_id, specialist)
        except asyncio.CancelledError:
            # The turn was cancelled: tell the browser and let the cancellation go on
            self._open.pop(question_id, None)
            await self._emit_closed(question_id, "cancelled")
            raise
        finally:
            self._open.pop(question_id, None)

        await self._emit_closed(question_id, reason)
        return answer

    def answer(self, question_id: str, answer: str | None) -> None:
        question = self._open.get(question_id)
        if question is None or question.future.done():
            raise NotFoundError("This question is no longer open.", code=ErrorCode.QUESTION_NOT_FOUND)
        question.future.set_result(answer)

    def skip_all(self) -> None:
        """Skip every open question (the conversation ends or the server shuts down)."""
        for question in list(self._open.values()):
            if not question.future.done():
                question.future.set_result(None)

    async def _emit_closed(self, question_id: str, reason: str) -> None:
        try:
            await self._emit(QuestionClosedEvent(question_id=question_id, reason=reason))
        except Exception as error:  # the stream must never break the subagent's run
            logger.warning("Could not publish question_closed: %s", error)


def create_web_ask_user_tool(topic: str, specialist: Specialist, broker: QuestionBroker, answers_log: list[dict]):
    """The ask_user tool of one subagent; same name, parameter and return values as the console version.

    answers_log gets {"topic", "question", "answer"} for every question (answer None when skipped), as in the
    console chat: the memory extraction reads these answers.
    """
    from agent_framework import tool

    @tool(name="ask_user")
    async def ask_user(question: str) -> dict[str, Any]:
        """
        Tool function that asks the user one question in the web chat and returns the answer.

        Args:
            question: The question in the user's language.

        Returns:
            {"answer": "..."}, or {"skipped": True} when the user skipped it or did not answer in time.
        """
        answer = await broker.ask(specialist, question)
        answers_log.append({"topic": topic, "question": question, "answer": answer or None})
        if not answer:
            return {"skipped": True}
        return {"answer": answer}

    return ask_user
