"""Validation of the concierge's reply before it reaches the browser or the saved conversation.

A reply that fails is reported as an error (AGENT_*), shown to the user and not saved, as the console chat
skips a refused or empty reply. Findings that do not stop the reply go to `warnings`.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.errors import AgentError, ErrorCode
from app.schemas.chat import clean_text

# Finish reasons that mean the model stopped at its output limit
TRUNCATED_FINISH_REASONS = {"length", "max_tokens", "max_output_tokens"}


class ValidatedReply(BaseModel):
    text: str = Field(min_length=1)
    kind: Literal["answer", "out_of_scope"]
    word_count: int = Field(ge=1)
    warnings: list[str] = Field(default_factory=list)


def _normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def validate_concierge_reply(
    response: Any,
    *,
    blocked: bool,
    refusal: str,
    max_chars: int,
    max_words: int,
) -> ValidatedReply:
    """Check one reply of conciergeAgent.

    Args:
        response: the AgentResponse of concierge_agent.run().
        blocked: BlockedReplyMonitor.is_last_reply_blocked("conciergeAgent"): the model refused or the content
            filter cut the reply; such a reply arrives without an error.
        refusal: scope_guard.refusal of config.yaml; the concierge's prompt uses the same sentence.
        max_chars: sanity limit (MAX_REPLY_CHARS).
        max_words: evaluation.max_answer_words.concierge (the prompt allows 300, a day-by-day plan 500).
    """
    if blocked:
        raise AgentError(
            "The reply was blocked by the content safety policy. Please rephrase your message.",
            code=ErrorCode.AGENT_REPLY_BLOCKED,
        )

    text = getattr(response, "text", None)
    if text is not None and not isinstance(text, str):
        raise AgentError("The concierge returned a reply that cannot be shown.", code=ErrorCode.AGENT_INVALID_REPLY)
    text = clean_text(text or "")
    if not text:
        raise AgentError("The concierge returned no answer. Please try again.", code=ErrorCode.AGENT_EMPTY_REPLY)
    if len(text) > max_chars:
        raise AgentError("The concierge's reply was too long to show.", code=ErrorCode.AGENT_INVALID_REPLY)

    warnings = []
    word_count = len(text.split())
    if word_count > max_words:
        warnings.append("WORD_LIMIT_EXCEEDED")
    if str(getattr(response, "finish_reason", None) or "").lower() in TRUNCATED_FINISH_REASONS:
        warnings.append("REPLY_TRUNCATED")

    # The concierge's own scope rule answers with the same sentence as the scope guard
    kind = "out_of_scope" if _normalize(text) == _normalize(refusal) else "answer"
    return ValidatedReply(text=text, kind=kind, word_count=word_count, warnings=warnings)
