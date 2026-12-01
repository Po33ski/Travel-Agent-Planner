"""The concierge with its four subagents as tools: create_agents() of execution/concierge_agent.py for the web.

Same agents, descriptions, data tools and middleware as the console chat. What differs, on purpose:
- ask_user is the web version (app/services/ask_user.py): the question goes to the browser and the subagent
  waits for the answer, instead of input() in the console.
- Every conversation gets its own BlockedReplyMonitor and QuestionGuard, and two more middleware: PanelCollector
  on the subagents (weather and hotel data for the side panel) and DelegationTracker on the concierge (status
  events).
- All agents share one AIProjectClient instead of opening one connection per agent.

Keep the agent names and descriptions in sync with execution/concierge_agent.py (CLAUDE.md, "Agent names").
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.schemas.chat import Specialist


@dataclass(frozen=True)
class SubagentSpec:
    # Must match agent_name in agents/concierge/*_subagent_config.yaml and the tool names declared in
    # agents/concierge/concierge_agent_deployment.py
    agent_name: str
    description: str
    specialist: Specialist
    # Shown with the subagent's questions, as in the console chat (create_ask_user_tool's topic)
    topic: str


SUBAGENTS: tuple[SubagentSpec, ...] = (
    SubagentSpec(
        "ragDataSubagent",
        "Travel guide knowledge base: attractions, restaurants, events, transportation and practical tips.",
        "guide",
        "travel guide",
    ),
    SubagentSpec(
        "webDataSubagent",
        "Web search: country information, entry rules such as visas, and current travel information.",
        "web",
        "web search",
    ),
    SubagentSpec(
        "weatherSubagent",
        "Daily weather forecast for a location and an optional date range (next 15 days).",
        "weather",
        "weather",
    ),
    SubagentSpec(
        "hotelSubagent",
        "Hotel search on Google Maps: picks the hotels that best match the user's wishes.",
        "hotel",
        "hotel",
    ),
)
CONCIERGE_AGENT_NAME = "conciergeAgent"
SPECIALIST_BY_AGENT: dict[str, Specialist] = {spec.agent_name: spec.specialist for spec in SUBAGENTS}


@dataclass
class ConciergeHooks:
    """What one conversation plugs into the agents."""

    # (topic, specialist) -> the ask_user FunctionTool of one subagent
    ask_user_tool: Callable[[str, Specialist], Any]
    blocked_reply_monitor: Any
    subagent_middleware: list[Any] = field(default_factory=list)
    concierge_middleware: list[Any] = field(default_factory=list)


class FoundryConciergeFactory:
    """Wraps the pre-deployed Foundry agents (agent as a tool), one set per conversation."""

    def __init__(self, project_client: Any):
        self.project_client = project_client

    def create(self, hooks: ConciergeHooks, memory_provider: Any) -> Any:
        # Imported here: classes.weather_services reads KEY_VAULT_URL at import time
        from agent_framework.foundry import FoundryAgent

        from classes.google_services import search_hotels_google_maps
        from classes.weather_services import get_forecast_weather
        from utils.agent_middleware import (
            add_todays_date_to_task,
            log_agent_replies,
            log_delegations,
            log_tool_calls,
            remove_citation_markers,
        )

        # The knowledge base (MCP) and web search run server-side, so their subagents get only ask_user
        data_tools: dict[str, list[Any]] = {
            "weatherSubagent": [get_forecast_weather],
            "hotelSubagent": [search_hotels_google_maps],
        }

        # A subagent sees only the task the concierge wrote, never the chat: no drop_foreign_tool_contents, but
        # add_todays_date_to_task for the date line. The panel collector comes last, so it is the innermost
        # function middleware and sees the tool's result as the tool returned it.
        subagent_middleware = [
            add_todays_date_to_task,
            hooks.blocked_reply_monitor,
            log_agent_replies,
            remove_citation_markers,
            log_tool_calls,
            *hooks.subagent_middleware,
        ]
        subagents = [
            FoundryAgent(
                project_client=self.project_client,
                agent_name=spec.agent_name,
                description=spec.description,
                tools=[*data_tools.get(spec.agent_name, []), hooks.ask_user_tool(spec.topic, spec.specialist)],
                middleware=subagent_middleware,
            )
            for spec in SUBAGENTS
        ]

        # as_tool(): a function tool named after the agent with one string argument "task"; the concierge's
        # server-side definition declares the same four tools. Without propagate_session every call is a new,
        # separate conversation of the subagent. Only the concierge gets the user's long-term memory.
        return FoundryAgent(
            project_client=self.project_client,
            agent_name=CONCIERGE_AGENT_NAME,
            tools=[subagent.as_tool() for subagent in subagents],
            middleware=[
                hooks.blocked_reply_monitor,
                remove_citation_markers,
                log_delegations,
                *hooks.concierge_middleware,
            ],
            context_providers=[memory_provider],
        )
