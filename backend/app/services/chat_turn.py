"""One turn of the web chat: the body of the loop of run_chat() in execution/concierge_agent.py.

Scope guard -> concierge (with the date line) -> validation of the reply -> events for the browser. Every outcome
ends with a "done" event; a failure also sends an "error" event, which the front end shows for 5 seconds.
"""

import asyncio
import logging
from typing import Any

from app.core.errors import AppError, ErrorCode
from app.core.exception_handlers import content_filter_details
from app.core.request_context import get_request_id
from app.core.settings import Settings
from app.schemas.chat import DoneEvent, ErrorEvent, ReplyEvent, StatusEvent, TurnStartedEvent
from app.schemas.errors import build_error_body
from app.schemas.panels import mark_recommended_hotels
from app.services.concierge_factory import CONCIERGE_AGENT_NAME
from app.services.conversation import ConversationRuntime, Turn, TurnStatus
from app.services.registry import AzureServices
from app.services.reply_validation import validate_concierge_reply

logger = logging.getLogger(__name__)


async def _emit_error(
    runtime: ConversationRuntime,
    code: ErrorCode,
    message: str,
    details: list[dict[str, Any]] | None = None,
) -> None:
    await runtime.emit(ErrorEvent(error=build_error_body(code, message, get_request_id(), details)))


async def run_turn(
    runtime: ConversationRuntime,
    turn: Turn,
    message: str,
    services: AzureServices,
    settings: Settings,
) -> None:
    from agent_framework.exceptions import ChatClientContentFilterException

    from classes.memory_extraction_services import ChatTurn
    from utils.utils import add_todays_date

    status: TurnStatus = "failed"
    cancelled = False
    try:
        await runtime.emit(TurnStartedEvent(conversation_id=runtime.id, turn_id=turn.id))
        runtime.blocked_reply_monitor.reset()
        runtime.question_guard.reset()

        # The scope guard decides first. It gets the end of the concierge's previous reply, so a short answer
        # to it ("yes", "three days") counts as part of the travel conversation.
        await runtime.emit(StatusEvent(stage="scope_check"))
        scope = await services.scope_guard.check(message, previous_reply=runtime.last_reply)
        if scope.error:
            logger.warning("Scope check failed, the concierge decides (%s s): %s", scope.duration_seconds, scope.error)
        else:
            logger.info("Scope: in_scope=%s (%s s): %s", scope.in_scope, scope.duration_seconds, scope.reason)
        if not scope.in_scope:
            # The concierge never sees the refused message, so it stays out of the conversation
            await runtime.emit(
                ReplyEvent(turn_id=turn.id, kind="out_of_scope", text=services.scope_guard.refusal)
            )
            status = "completed"
            return

        await runtime.emit(StatusEvent(stage="thinking"))
        questions_before = len(runtime.specialist_answers)
        # The agents do not know the current date, so it is put in front of the message.
        # The saved conversation keeps the message as the user wrote it.
        async with asyncio.timeout(settings.agent_turn_timeout_seconds):
            response = await runtime.agent.run(add_todays_date(message), session=runtime.session)

        reply = validate_concierge_reply(
            response,
            blocked=runtime.blocked_reply_monitor.is_last_reply_blocked(CONCIERGE_AGENT_NAME),
            refusal=services.scope_guard.refusal,
            max_chars=settings.max_reply_chars,
            max_words=services.config["evaluation"]["max_answer_words"]["concierge"],
        )
        runtime.last_reply = reply.text
        mark_recommended_hotels(turn.panels, reply.text)
        # A refusal is neither a valid fine-tuning example nor something to remember
        if reply.kind == "answer":
            runtime.turns.append(ChatTurn(message, reply.text, runtime.specialist_answers[questions_before:]))

        await runtime.emit(
            ReplyEvent(
                turn_id=turn.id,
                kind=reply.kind,
                text=reply.text,
                panels=list(turn.panels),
                warnings=[*reply.warnings, *turn.warnings],
            )
        )
        status = "completed"

    except ChatClientContentFilterException as error:
        # The content filter blocked the input of the scope guard, the concierge or one of the subagents
        await _emit_error(
            runtime,
            ErrorCode.CONTENT_FILTERED,
            "Your request was blocked by the content safety policy. Please rephrase your message.",
            content_filter_details(error),
        )
    except TimeoutError:
        logger.warning("Turn %s timed out after %s s", turn.id, settings.agent_turn_timeout_seconds)
        await _emit_error(runtime, ErrorCode.AGENT_TIMEOUT, "The concierge took too long to answer. Please try again.")
    except asyncio.CancelledError:
        status, cancelled = "cancelled", True
    except AppError as error:
        logger.warning("Turn %s failed: %s %s", turn.id, error.code, error.message)
        await _emit_error(runtime, error.code, error.message, error.details)
    except Exception as error:
        logger.exception("Turn %s failed", turn.id)
        details = (
            [{"field": None, "message": type(error).__name__, "type": "exception"}]
            if settings.expose_error_details
            else None
        )
        await _emit_error(runtime, ErrorCode.AGENT_FAILED, "The travel concierge could not answer. Please try again.", details)
    finally:
        turn.status = status
        runtime.touch()
        await runtime.emit(DoneEvent(turn_id=turn.id, status=status))
        await turn.log.close()

    if cancelled:
        raise asyncio.CancelledError()
