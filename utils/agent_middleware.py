"""Middleware shared by the scripts that run the agents."""

import copy
import json
import re
from collections.abc import Mapping

from agent_framework import (
    AgentContext,
    AgentMiddleware,
    Content,
    FunctionInvocationContext,
    FunctionMiddleware,
    Message,
    ResponseStream,
)

from utils.utils import TODAYS_DATE_PREFIX, add_todays_date

# Contents of an agent's own tool loop: the function call and its raw result
TOOL_CONTENT_TYPES = {"function_call", "function_result"}
# Characters of an agent's reply shown by log_agent_replies
REPLY_PREVIEW_CHARS = 1500
# Characters of the content filter results shown by BlockedReplyMonitor
FILTER_DETAILS_CHARS = 2000
# Citation markers in a model's text: "\u30109:3\u2020source\u3011" (knowledge base) and the private-use form around
# "cite". Brackets without the dagger are normal text (e.g. Japanese) and stay.
CITATION_MARKERS = re.compile("[ \\t]*(?:\u3010[^\u3010\u3011]*\u2020[^\u3010\u3011]*\u3011|\ue200cite[^\ue200\ue201]*\ue201)")
# The question tool of the concierge's subagents
ASK_USER_TOOL_NAME = "ask_user"
# A real question has one of these: ASCII, full-width, Arabic and Greek question mark
QUESTION_MARKS = ("?", "\uff1f", "\u061f", "\u037e")


async def log_tool_calls(context: FunctionInvocationContext, call_next):
    """Function middleware: print every local tool call and the start of its result."""
    print(f"[TOOL] -> {context.function.name}({context.arguments})")
    await call_next()

    # The framework wraps the tool's return value in a list of Content objects
    result = context.result
    if isinstance(result, list):
        result = " ".join(str(getattr(item, "text", None) or item) for item in result)
    print(f"[TOOL] <- {context.function.name}: {str(result)[:200]}")


async def log_manager_decisions(context: AgentContext, call_next):
    """Agent middleware for the Magentic manager: print the decision of every progress check.

    At the start of each round the orchestrator asks the manager for a progress ledger (JSON):
    is the request satisfied, is the team making progress, which agent goes next and with what
    instruction. The manager's other replies (facts, plan, final answer) are skipped.
    """
    await call_next()

    ledger = _parse_progress_ledger(getattr(context.result, "text", None) or "")
    if ledger is None:
        return

    def field(name, key):
        item = ledger.get(name)
        return item.get(key) if isinstance(item, dict) else None

    if field("is_request_satisfied", "answer"):
        print(f"[MANAGER] Request satisfied: {field('is_request_satisfied', 'reason')}")
        return

    print(
        f"[MANAGER] Next agent: {field('next_speaker', 'answer')} "
        f"(progress: {field('is_progress_being_made', 'answer')}, loop: {field('is_in_loop', 'answer')})"
    )
    print(f"[MANAGER]   Why: {field('next_speaker', 'reason')}")
    print(f"[MANAGER]   Instruction: {field('instruction_or_question', 'answer')}")


async def log_agent_replies(context: AgentContext, call_next):
    """Agent middleware for the specialist agents: print what the agent sent back to the manager
    (Magentic) or to the concierge (concierge subagents).

    The reply is what the manager or the concierge bases its next step on. A reasoning summary
    is printed too when the model returned one.
    """
    await call_next()

    agent_name = context.agent.name
    on_final_response(context, lambda response: _print_agent_reply(agent_name, response))


def _print_agent_reply(agent_name, response):
    for message in getattr(response, "messages", None) or []:
        for content in message.contents:
            if content.type == "text_reasoning" and content.text:
                print(f"[AGENT] {agent_name} reasoning: {content.text[:REPLY_PREVIEW_CHARS]}")

    reply = getattr(response, "text", None) or "(empty reply)"
    shortened = " ..." if len(reply) > REPLY_PREVIEW_CHARS else ""
    print(f"[AGENT] {agent_name} replied: {reply[:REPLY_PREVIEW_CHARS]}{shortened}")


def on_final_response(context: AgentContext, handle):
    """Call handle(response) with the agent's final response, also when the run streams.

    In a non-streaming run (Magentic) context.result is the response. In a streaming run (an agent
    called as a tool: as_tool() always streams) it is a ResponseStream, and the final response exists
    only after the caller has read the stream, so handle runs as a result hook of the stream.
    Diagnostics must never break a run, so an error in handle is only printed.
    """

    def safe_handle(response):
        try:
            handle(response)
        except Exception as error:
            print(f"[MIDDLEWARE] {context.agent.name}: check of the final response failed ({error})")

    if isinstance(context.result, ResponseStream):
        # A result hook that returns None leaves the final response unchanged
        context.result.with_result_hook(lambda response: safe_handle(response))
    elif context.result is not None:
        safe_handle(context.result)


async def add_todays_date_to_task(context: AgentContext, call_next):
    """Agent middleware for the concierge's subagents: put today's date in front of the task.

    A subagent called as a tool receives only the task the concierge wrote, not the user's message
    with its date line. It needs the date to turn relative dates (also in the user's answer to its
    own question) into YYYY-MM-DD dates and to check the 15-day forecast range.
    """
    if context.messages:
        task = context.messages[-1]
        if task.role == "user" and task.text and not task.text.startswith(TODAYS_DATE_PREFIX):
            # A new message: the original one belongs to the caller
            context.messages[-1] = Message("user", [add_todays_date(task.text)])
    await call_next()


async def remove_citation_markers(context: AgentContext, call_next):
    """Agent middleware for the concierge and its subagents: remove citation markers from the reply.

    Foundry gives the model a marker such as "\u30109:3\u2020source\u3011" for every passage of the knowledge base and connects
    the marker in the reply with the passage's file (url_citation annotation). Nothing here uses the annotations and
    the file is in a private storage account. The prompt of ragDataSubagent forbids the markers (section "Output
    contract"); this middleware makes sure that none of them gets through.
    Put it last among the agent middleware, so the others (log, evaluation) see the cleaned reply.
    """
    await call_next()
    on_final_response(context, _remove_citation_markers)


def _remove_citation_markers(response):
    for message in getattr(response, "messages", None) or []:
        for content in message.contents:
            if content.type == "text" and content.text:
                content.text = CITATION_MARKERS.sub("", content.text)


async def log_delegations(context: FunctionInvocationContext, call_next):
    """Function middleware for the concierge: print every task it gives a subagent (agent as a tool).

    The subagent's reply is printed by log_agent_replies on the subagent itself.
    """
    arguments = context.arguments
    task = arguments.get("task") if isinstance(arguments, Mapping) else getattr(arguments, "task", arguments)
    print(f"[CONCIERGE] -> {context.function.name}: {task}")
    await call_next()


def _parse_progress_ledger(text):
    """Return the progress ledger found in the manager's reply, or None when the reply is not one."""
    start = text.find("{")
    if start == -1:
        return None
    try:
        # raw_decode reads the first JSON object and ignores anything after it
        ledger, _ = json.JSONDecoder().raw_decode(text[start:])
    except ValueError:
        return None
    if isinstance(ledger, dict) and "next_speaker" in ledger:
        return ledger
    return None


class QuestionGuard(FunctionMiddleware):
    """
    Function middleware for the concierge's subagents: decides which ask_user calls reach the user.

    The system prompts limit the questions, but nothing makes the model follow them: gpt-5-mini sometimes sends
    many ask_user calls at once (multi_tool_use.parallel), the first one a real question and the others fillers
    such as "Extra dummy to satisfy wrapper - ignore". Parallel calls cannot be turned off for a Foundry prompt
    agent. So a call is rejected, without showing anything, when
    - the user already got max_questions questions for this message, from all subagents together;
    - its text is not a question (no question mark);
    - another question of the same subagent run is still waiting for its answer.
    A rejected call is not counted. Its result is {"skipped": true, "reason": ...}: the subagent goes on with its
    defaults, as when the user skips a question.

    One instance per conversation, shared by the four subagents. Call reset() before every user message.
    """

    def __init__(self, max_questions):
        self.max_questions = max_questions
        self._asked = 0
        # Subagent runs with a question that waits for its answer
        self._waiting_runs = set()

    def reset(self):
        """A new user message: the count starts again."""
        self._asked = 0

    async def process(self, context, call_next):
        if context.function.name != ASK_USER_TOOL_NAME:
            await call_next()
            return

        # The list of tools is created for each run of an agent, so it tells two runs of a subagent apart
        run_id = id(context.tools) if context.tools is not None else id(context.function)
        reason = self._reject_reason(run_id, context.arguments)
        if reason is not None:
            print(f"[QUESTION] Rejected, not shown to the user: {reason}")
            context.result = [Content.from_text(json.dumps({"skipped": True, "reason": reason}))]
            return

        # No await between the check and these lines: parallel calls cannot pass the check together
        self._asked += 1
        self._waiting_runs.add(run_id)
        try:
            await call_next()
        finally:
            self._waiting_runs.discard(run_id)

    def _reject_reason(self, run_id, arguments):
        if self._asked >= self.max_questions:
            return "The question limit for this message is reached. Go on without asking."
        question = arguments.get("question") if isinstance(arguments, Mapping) else getattr(arguments, "question", None)
        if not any(mark in str(question or "") for mark in QUESTION_MARKS):
            return "This is not a question. Call ask_user only with a real question to the user, or not at all."
        if run_id in self._waiting_runs:
            return "Only one question at a time. Do not ask this one again; use the answer to the other question."
        return None


class BlockedReplyMonitor(AgentMiddleware):
    """
    Agent middleware that detects replies the model refused or the content filter cut off.
    Such a reply arrives without an error: the text ends early and a refusal such as
    "I'm sorry, but I cannot assist with that request." takes its place. Add one shared
    instance to every agent. The details are printed as [GUARDRAIL] lines.
    """

    def __init__(self):
        # Agent name -> whether its latest reply was refused or blocked
        self._last_reply_blocked = {}

    def reset(self):
        """Forget the recorded replies, e.g. before the next run."""
        self._last_reply_blocked.clear()

    def is_last_reply_blocked(self, agent_name):
        """Return True when the latest reply of this agent was refused or blocked."""
        return self._last_reply_blocked.get(agent_name, False)

    async def process(self, context, call_next):
        await call_next()

        agent_name = context.agent.name
        on_final_response(context, lambda response: self._check_reply(agent_name, response))

    def _check_reply(self, agent_name, response):
        details = _describe_blocked_reply(response)
        self._last_reply_blocked[agent_name] = details is not None
        if details is None:
            return

        print(f"[GUARDRAIL] {agent_name}: the reply was refused by the model or cut off by the content filter.")
        for label, value in details.items():
            print(f"[GUARDRAIL]   {label}: {value}")


def _describe_blocked_reply(response):
    """Return what is known about a refused or filtered reply, or None for a normal reply."""
    # The framework turns a "refusal" part of the reply into text content with this marker
    refusals = [
        content.text
        for message in getattr(response, "messages", None) or []
        for content in message.contents
        if content.type == "text" and content.additional_properties.get("model_output_kind") == "refusal"
    ]
    finish_reason = str(getattr(response, "finish_reason", None) or "")
    if not refusals and finish_reason != "content_filter":
        return None

    details = {}
    if refusals:
        details["Refusal"] = " ".join(refusals)
    if finish_reason:
        details["Finish reason"] = finish_reason
    try:
        details.update(_service_details(response))
    except Exception as error:
        # Diagnostics must never break a run
        details["Service details"] = f"not available ({error})"
    return details


def _service_details(response):
    """Collect what the service reported: status, incomplete reason and content filter results."""
    # AgentResponse -> ChatResponse -> the provider's response object
    raw = response
    while getattr(raw, "raw_representation", None) is not None:
        raw = raw.raw_representation
    if isinstance(raw, list) and raw:
        raw = raw[-1]

    details = {}
    if getattr(raw, "status", None):
        details["Status"] = raw.status
    if getattr(raw, "incomplete_details", None) is not None:
        details["Incomplete details"] = raw.incomplete_details

    # Content filter results have no fixed place in the response, so every field named *filter* is collected
    if callable(getattr(raw, "model_dump", None)):
        filter_fields = {}
        _collect_filter_fields(raw.model_dump(), "", filter_fields)
        details["Content filter results"] = (
            json.dumps(filter_fields, default=str)[:FILTER_DETAILS_CHARS] if filter_fields else "none reported"
        )
    return details


def _collect_filter_fields(node, path, found):
    """Walk a response dictionary and collect the non-empty fields whose name contains 'filter'."""
    if isinstance(node, dict):
        for key, value in node.items():
            if "filter" in str(key).lower():
                if value:
                    found[f"{path}{key}"] = value
            else:
                _collect_filter_fields(value, f"{path}{key}.", found)
    elif isinstance(node, list):
        for index, item in enumerate(node):
            _collect_filter_fields(item, f"{path}{index}.", found)


async def drop_foreign_tool_contents(context: AgentContext, call_next):
    """Agent middleware: remove other agents' function calls and results from the incoming messages.

    A group chat workflow shares every agent's reply with the other agents, including the
    function call and its raw result. An agent that continues its server-side conversation
    sends such a result without the matching call, which the service rejects with
    "No tool call found for function call output". The agents only need each other's text
    answers, so the tool contents are dropped. The agent's own tool loop runs below this
    middleware and is not affected.
    """
    cleaned_messages = []
    for message in context.messages:
        contents = [content for content in message.contents if content.type not in TOOL_CONTENT_TYPES]
        if len(contents) == len(message.contents):
            cleaned_messages.append(message)
        elif contents:
            # Copy: the same Message object is shared with the other agents and the workflow events
            message = copy.copy(message)
            message.contents = contents
            cleaned_messages.append(message)

    context.messages[:] = cleaned_messages
    await call_next()
