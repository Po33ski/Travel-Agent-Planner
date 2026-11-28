"""Memory proposals waiting for the user's decision.

At the end of a conversation the memory extraction proposes profile updates and trips; as in the console chat,
nothing is saved until the user accepts. The proposal waits here (in memory, per replica) for PROPOSAL_TTL_MINUTES.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.errors import ErrorCode, NotFoundError


@dataclass
class StoredProposal:
    id: uuid.UUID
    user_id: str
    conversation_id: uuid.UUID
    # The service-side conversation ID, stored with every saved trip (as in the console chat)
    service_conversation_id: str | None
    proposal: Any  # classes.memory_extraction_services.MemoryProposal
    expires_at: datetime


class ProposalStore:
    def __init__(self, ttl_minutes: int):
        self.ttl = timedelta(minutes=ttl_minutes)
        self._proposals: dict[uuid.UUID, StoredProposal] = {}

    def add(
        self, user_id: str, conversation_id: uuid.UUID, service_conversation_id: str | None, proposal: Any
    ) -> StoredProposal:
        self.purge_expired()
        stored = StoredProposal(
            id=uuid.uuid4(),
            user_id=user_id,
            conversation_id=conversation_id,
            service_conversation_id=service_conversation_id,
            proposal=proposal,
            expires_at=datetime.now(timezone.utc) + self.ttl,
        )
        self._proposals[stored.id] = stored
        return stored

    def get(self, proposal_id: uuid.UUID, user_id: str) -> StoredProposal:
        stored = self._proposals.get(proposal_id)
        # Another user's proposal is reported as missing, so its existence is not revealed
        if stored is None or stored.user_id != user_id or stored.expires_at <= datetime.now(timezone.utc):
            raise NotFoundError("This memory proposal is no longer available.", code=ErrorCode.PROPOSAL_NOT_FOUND)
        return stored

    def remove(self, proposal_id: uuid.UUID) -> None:
        self._proposals.pop(proposal_id, None)

    def remove_user(self, user_id: str) -> None:
        for proposal_id in [key for key, value in self._proposals.items() if value.user_id == user_id]:
            del self._proposals[proposal_id]

    def purge_expired(self) -> None:
        now = datetime.now(timezone.utc)
        for proposal_id in [key for key, value in self._proposals.items() if value.expires_at <= now]:
            del self._proposals[proposal_id]
