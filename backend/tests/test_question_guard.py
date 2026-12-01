"""The limit of the subagents' questions, in the real agent_framework pipeline (agent as a tool) with a scripted model."""

import asyncio
import json

import pytest
from agent_framework import (
    Agent,
    BaseChatClient,
    ChatResponse,
    ChatResponseUpdate,
    Content,
    FunctionInvocationLayer,
    Message,
    ResponseStream,
)

from app.schemas.chat import QuestionEvent
from app.services.ask_user import QuestionBroker, create_web_ask_user_tool
from utils.agent_middleware import QuestionGuard

# The calls of 2026-12-01: one real question and fillers, all in one response of the model
REAL = "What do you enjoy most about tango travel: shows, milongas, classes or museums?"
FILLERS = [
    "Skipped question to satisfy tool wrapper - please ignore",
    "Extra dummy to satisfy wrapper - ignore",
    "This call shouldn't be here but included due wrapper - ignore",
]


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


def ask(*questions):
    return [("ask_user", {"question": question}) for question in questions]


class Chat:
    """The question broker of a conversation with a user who answers every question that is shown."""

    def __init__(self, max_questions=3):
        self.guard = QuestionGuard(max_questions)
        self.shown = []
        self.answers_log = []
        self.clients = {}
        self.broker = QuestionBroker(5, self._emit)

    async def _emit(self, event):
        if isinstance(event, QuestionEvent):
            self.shown.append(event.question)
            # Later, so that parallel calls meet while the question is still open
            asyncio.get_running_loop().call_later(0.05, self.broker.answer, event.question_id, "milongas")

    def subagent(self, name, *steps):
        self.clients[name] = ScriptedClient(*steps)
        return Agent(
            client=self.clients[name],
            name=name,
            tools=[create_web_ask_user_tool(name, "guide", self.broker, self.answers_log)],
            middleware=[self.guard],
        )

    def run(self, concierge_calls, *subagents):
        self.guard.reset()
        calls = [(name, {"task": "Plan a trip."}) for name in concierge_calls]
        concierge = Agent(
            client=ScriptedClient(calls, "Done."), name="concierge", tools=[agent.as_tool() for agent in subagents]
        )
        assert asyncio.run(concierge.run("Tango trip")).text == "Done."


@pytest.mark.parametrize(
    "questions",
    [
        [REAL, *FILLERS, *FILLERS, *FILLERS, "Filler?", "Filler 2?"],
        # The real question does not have to come first
        [*FILLERS, REAL],
    ],
)
def test_only_the_real_question_of_a_parallel_batch_is_shown(questions):
    chat = Chat()
    chat.run(["guide"], chat.subagent("guide", ask(*questions), "Found."))

    assert chat.shown == [REAL]
    # The fillers do not reach the memory extraction either
    assert [entry["question"] for entry in chat.answers_log] == [REAL]
    # Every call gets a result (the service rejects a call without one), and the real one gets the answer
    results = [json.loads(result) for result in chat.clients["guide"].tool_results]
    assert len(results) == len(questions)
    assert [result for result in results if "answer" in result] == [{"answer": "milongas"}]
    assert all(result["skipped"] and result["reason"] for result in results if "answer" not in result)


def test_at_most_three_questions_per_message_and_a_new_count_for_the_next_message():
    chat = Chat()
    steps = [ask(f"Question {number}?") for number in range(1, 6)]
    chat.run(["guide"], chat.subagent("guide", *steps, "Found."))
    assert chat.shown == ["Question 1?", "Question 2?", "Question 3?"]

    chat.run(["guide"], chat.subagent("guide", ask("Next message?"), "Found."))
    assert chat.shown[3:] == ["Next message?"]


def test_the_limit_counts_the_questions_of_all_subagents():
    chat = Chat()
    names = ["guide", "web", "weather", "hotel"]
    chat.run(names, *[chat.subagent(name, ask(f"{name}?"), "Found.") for name in names])
    # Different subagents may ask at the same time, up to the limit
    assert len(chat.shown) == 3


def test_parallel_runs_of_one_subagent_may_each_ask():
    """Two tasks for the same subagent in one step of the concierge (e.g. two cities) are two runs."""
    chat = Chat()
    subagent = chat.subagent("guide", ask("Lisbon?"), ask("Porto?"), "Found.", "Found.")
    chat.run(["guide", "guide"], subagent)
    assert sorted(chat.shown) == ["Lisbon?", "Porto?"]


@pytest.mark.parametrize("question", ["Cicho czy w centrum?", "静かですか？", "هل تفضل الهدوء؟"])
def test_a_question_in_another_language_is_shown(question):
    chat = Chat()
    chat.run(["guide"], chat.subagent("guide", ask(question), "Found."))
    assert chat.shown == [question]


def test_a_rejected_call_does_not_use_up_the_limit():
    chat = Chat(max_questions=1)
    chat.run(["guide"], chat.subagent("guide", ask(FILLERS[0]), ask(REAL), "Found."))
    assert chat.shown == [REAL]


def test_every_conversation_has_the_guard_on_its_subagents(client, services, app):
    assert client.post("/api/v1/conversations").status_code == 201
    runtime = next(iter(app.state.conversations._conversations.values()))
    assert runtime.question_guard.max_questions == services.config["specialist_questions"]["max_per_message"]
    assert runtime.question_guard in services.concierge_factory.agents[0].hooks.subagent_middleware
    # A new message starts the count again
    runtime.question_guard._asked = 3
    client.post(f"/api/v1/conversations/{runtime.id}/messages", json={"message": "Rome trip"})
    assert runtime.question_guard._asked == 0
