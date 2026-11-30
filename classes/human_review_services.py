import threading
from typing import Any, Dict
from agent_framework import FunctionTool, tool

# Human in the loop: the concierge's subagents ask the user questions about their own topic.

# The concierge can call several subagents at once (one worker thread each), so their questions
# are shown one after another instead of mixing in the console
_QUESTION_LOCK = threading.Lock()


def create_ask_user_tool(topic: str, answers_log: list | None = None) -> FunctionTool:
    """Return the ask_user tool of one concierge subagent (execution/concierge_agent.py).

    The subagents run as tools of the concierge (agent as a tool), and the framework cannot pause
    a subagent's tool call and resume it through the concierge's run. So the subagent asks the user
    itself, in the console, while its run waits. Its system prompt limits the questions to its topic.

    Args:
        topic: What the subagent is responsible for, shown above its question (e.g. "hotels").
        answers_log: Optional list that gets {"topic", "question", "answer"} for every question (answer None
            when skipped). The chat gives it to the memory extraction, because these answers (hotel wishes,
            citizenship, interests) are not in the concierge's replies.
    """

    @tool(name="ask_user")
    def ask_user(question: str) -> Dict[str, Any]:
        """
        Tool function that asks the user one question in the console and returns the answer.
        Agent Framework runs a sync tool in a worker thread, so input() does not block the event loop.

        Args:
            question: The question in the user's language.

        Returns:
            {"answer": "..."}, or {"skipped": True} when the user only pressed Enter.
        """
        with _QUESTION_LOCK:
            print("\n" + "=" * 50)
            print(f"QUESTION FROM THE {topic.upper()} SPECIALIST:")
            print("=" * 50)
            print(question)
            print("=" * 50)
            try:
                answer = input("Your answer (Enter to skip): ").strip()
            except (EOFError, KeyboardInterrupt):
                answer = ""
            if answers_log is not None:
                answers_log.append({"topic": topic, "question": question, "answer": answer or None})

        if not answer:
            return {"skipped": True}
        return {"answer": answer}

    return ask_user


# The concierge's subagents have ask_user in their server-side definition, so the evaluation must also
# run one. Nobody answers there: every question is skipped, as when the user presses Enter, and the
# subagent goes on with its defaults (the hotel subagent keeps its choice).
@tool(name="ask_user")
def skip_concierge_questions(question: str) -> Dict[str, Any]:
    """Stand-in for ask_user in the concierge evaluation: skips every question without asking."""
    return {"skipped": True}
