"""The open web conversations: creating them, running turns, ending them and clearing idle ones.

Conversations live in the memory of the process (as the console keeps one AgentSession for the whole chat), so
the back end runs as ONE replica for now (Container Apps: max replicas 1). AgentSession.to_dict()/from_dict()
make it possible to persist sessions later (azure_app_config.md, section 9); the open questions and the
running turn would then need sticky sessions or a shared channel.
"""

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from app.auth.models import AuthenticatedUser
from app.core.errors import ConflictError, ErrorCode, NotFoundError
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.settings import Settings
from app.services.ask_user import create_web_ask_user_tool
from app.services.chat_turn import run_turn
from app.services.concierge_factory import ConciergeHooks
from app.services.conversation import ConversationRuntime, DelegationTracker, PanelCollector, Turn, utc_now
from app.services.memory_service import MemoryService
from app.services.proposals import ProposalStore, StoredProposal
from app.services.registry import ServiceRegistry

logger = logging.getLogger(__name__)

SWEEP_INTERVAL_SECONDS = 60
SHUTDOWN_SAVE_TIMEOUT_SECONDS = 20


@dataclass
class EndOutcome:
    turns: int
    saved_for_fine_tuning: bool
    memory_extraction_failed: bool
    proposal: StoredProposal | None


def _service_conversation_id(session: Any) -> str | None:
    value = getattr(session, "service_session_id", None)
    return value if isinstance(value, str) else None


class ConversationManager:
    def __init__(self, settings: Settings, registry: ServiceRegistry, proposals: ProposalStore):
        self.settings = settings
        self.registry = registry
        self.proposals = proposals
        self._conversations: dict[uuid.UUID, ConversationRuntime] = {}
        self._lock = asyncio.Lock()
        self._rate_limiter = SlidingWindowRateLimiter(settings.messages_per_minute)
        self._sweeper: asyncio.Task | None = None

    # ------------------------------------------------------------------ lifecycle

    def start(self) -> None:
        self._sweeper = asyncio.create_task(self._sweep_loop(), name="conversation-sweeper")

    async def shutdown(self) -> None:
        """Stop the sweeper, cancel running turns and save the answered turns for fine-tuning, as at 'exit'."""
        if self._sweeper:
            self._sweeper.cancel()
        runtimes = list(self._conversations.values())
        for runtime in runtimes:
            await self._remove(runtime)
        if not self.registry.ready:
            return
        try:
            await asyncio.wait_for(
                asyncio.gather(*(self._save_turns(runtime) for runtime in runtimes), return_exceptions=True),
                SHUTDOWN_SAVE_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            logger.warning("Saving the open conversations at shutdown timed out")

    # ------------------------------------------------------------------ conversations

    def _count(self, user_id: str) -> int:
        return sum(1 for runtime in self._conversations.values() if runtime.user_id == user_id)

    def _check_limit(self, user_id: str) -> None:
        if self._count(user_id) >= self.settings.max_conversations_per_user:
            raise ConflictError(
                "You have too many open conversations. End one before starting a new one.",
                code=ErrorCode.CONVERSATION_LIMIT,
            )

    async def create(self, user: AuthenticatedUser) -> ConversationRuntime:
        from classes.user_memory_services import UserMemoryProvider

        services = await self.registry.get()
        self._check_limit(user.user_id)

        # Reads the profile and the newest trips (Cosmos DB, blocking): the note goes with the first message
        memory_provider = await asyncio.to_thread(UserMemoryProvider, services.memory_store, user.user_id)
        runtime = ConversationRuntime(
            user_id=user.user_id,
            memory_provider=memory_provider,
            question_timeout_seconds=self.settings.question_timeout_seconds,
            max_questions_per_message=services.config["specialist_questions"]["max_per_message"],
        )
        hooks = ConciergeHooks(
            ask_user_tool=lambda topic, specialist: create_web_ask_user_tool(
                topic, specialist, runtime.broker, runtime.specialist_answers
            ),
            blocked_reply_monitor=runtime.blocked_reply_monitor,
            subagent_middleware=[runtime.question_guard, PanelCollector(runtime)],
            concierge_middleware=[DelegationTracker(runtime)],
        )
        runtime.agent = services.concierge_factory.create(hooks, memory_provider)
        # One session for the whole conversation: the service stores the history and the session points to it.
        # It is updated only after a complete turn, so a turn that fails leaves it at the previous one.
        runtime.session = runtime.agent.create_session()

        async with self._lock:
            self._check_limit(user.user_id)
            self._conversations[runtime.id] = runtime
        logger.info("Conversation %s started (memory note: %s)", runtime.id, bool(memory_provider.note))
        return runtime

    def get(self, conversation_id: uuid.UUID, user: AuthenticatedUser) -> ConversationRuntime:
        runtime = self._conversations.get(conversation_id)
        # Another user's conversation is reported as missing, so its existence is not revealed
        if runtime is None or runtime.user_id != user.user_id or runtime.ended:
            raise NotFoundError("This conversation is not open (any more).", code=ErrorCode.CONVERSATION_NOT_FOUND)
        return runtime

    def user_conversations(self, user_id: str) -> list[ConversationRuntime]:
        return [runtime for runtime in self._conversations.values() if runtime.user_id == user_id]

    # ------------------------------------------------------------------ turns

    async def start_turn(self, runtime: ConversationRuntime, message: str) -> Turn:
        services = await self.registry.get()
        if runtime.busy:
            raise ConflictError(
                "The concierge is still answering your previous message.", code=ErrorCode.CONVERSATION_BUSY
            )
        self._rate_limiter.check(runtime.user_id)

        turn = Turn()
        runtime.current_turn = turn
        runtime.touch()
        turn.task = asyncio.create_task(
            run_turn(runtime, turn, message, services, self.settings), name=f"turn-{turn.id}"
        )
        turn.task.add_done_callback(_report_task_error)
        return turn

    def get_turn(self, runtime: ConversationRuntime, turn_id: uuid.UUID) -> Turn:
        turn = runtime.current_turn
        if turn is None or turn.id != turn_id:
            raise NotFoundError("This turn is not available (any more).", code=ErrorCode.TURN_NOT_FOUND)
        return turn

    def cancel_turn(self, runtime: ConversationRuntime, turn_id: uuid.UUID) -> bool:
        turn = self.get_turn(runtime, turn_id)
        if turn.task is not None and not turn.task.done():
            turn.task.cancel()
            return True
        return False

    # ------------------------------------------------------------------ end

    async def end(self, runtime: ConversationRuntime) -> EndOutcome:
        """Save the chat for fine-tuning and let the small model propose what to remember (run_session() of the
        console chat). The proposal is saved only when the user accepts it (POST /memory/proposals/{id}/accept).
        """
        if runtime.busy:
            raise ConflictError(
                "Wait for the concierge's answer before ending the conversation.", code=ErrorCode.CONVERSATION_BUSY
            )
        services = await self.registry.get()
        await self._remove(runtime)

        turns = list(runtime.turns)
        if not turns:
            return EndOutcome(0, False, False, None)

        memory = MemoryService(services.memory_store)
        saved = await memory.save_for_fine_tuning(runtime.user_id, turns)
        try:
            current_preferences = await memory.get_preferences(runtime.user_id)
        except Exception as error:
            logger.error("Reading the profile failed, no memory is proposed: %s", error)
            return EndOutcome(len(turns), saved, True, None)

        proposal = await services.memory_extractor.extract(turns, current_preferences)
        if proposal is None:
            return EndOutcome(len(turns), saved, True, None)
        if proposal.is_empty():
            return EndOutcome(len(turns), saved, False, None)
        stored = self.proposals.add(runtime.user_id, runtime.id, _service_conversation_id(runtime.session), proposal)
        return EndOutcome(len(turns), saved, False, stored)

    async def discard(self, runtime: ConversationRuntime) -> None:
        """Close the conversation without saving anything."""
        await self._remove(runtime)

    async def _remove(self, runtime: ConversationRuntime) -> None:
        async with self._lock:
            self._conversations.pop(runtime.id, None)
        runtime.ended = True
        runtime.broker.skip_all()
        turn = runtime.current_turn
        if turn is not None and turn.task is not None and not turn.task.done():
            turn.task.cancel()
            await asyncio.gather(turn.task, return_exceptions=True)

    async def _save_turns(self, runtime: ConversationRuntime) -> None:
        if runtime.turns:
            services = await self.registry.get()
            await MemoryService(services.memory_store).save_for_fine_tuning(runtime.user_id, list(runtime.turns))

    # ------------------------------------------------------------------ memory changes

    async def refresh_memory(self, user_id: str) -> bool:
        """Rebuild the memory note of the user's open conversations after a change.

        Returns True when one of them already sent the note: the service keeps it in the stored conversation, so
        the change applies from the next conversation (as in the console chat).
        """
        applies_later = False
        for runtime in self.user_conversations(user_id):
            try:
                await asyncio.to_thread(runtime.memory_provider.refresh)
            except Exception as error:
                logger.warning("Refreshing the memory of conversation %s failed: %s", runtime.id, error)
            if runtime.session is not None and runtime.memory_provider.note_was_sent(runtime.session):
                applies_later = True
        return applies_later

    def forget_turns(self, user_id: str) -> None:
        """After 'forget all': the turns of the open conversations are not saved either (as /forget all)."""
        for runtime in self.user_conversations(user_id):
            runtime.turns.clear()
            runtime.specialist_answers.clear()
        self.proposals.remove_user(user_id)

    # ------------------------------------------------------------------ idle conversations

    async def _sweep_loop(self) -> None:
        while True:
            await asyncio.sleep(SWEEP_INTERVAL_SECONDS)
            try:
                await self.sweep()
            except Exception:
                logger.exception("Sweeping idle conversations failed")

    async def sweep(self) -> None:
        """End the conversations idle for CONVERSATION_IDLE_MINUTES: their turns are saved for fine-tuning, as
        at 'exit'; no memory is proposed, because nobody is there to accept it.
        """
        self.proposals.purge_expired()
        self._rate_limiter.forget_idle()
        limit = utc_now() - timedelta(minutes=self.settings.conversation_idle_minutes)
        for runtime in [r for r in self._conversations.values() if not r.busy and r.last_activity_at < limit]:
            logger.info("Conversation %s ended after %s idle minutes", runtime.id, self.settings.conversation_idle_minutes)
            await self._remove(runtime)
            await self._save_turns(runtime)


def _report_task_error(task: asyncio.Task) -> None:
    if not task.cancelled() and task.exception() is not None:
        logger.error("Turn task %s ended with an error: %r", task.get_name(), task.exception())
