"""Citation markers are removed from the replies, in the real agent_framework pipeline (agent as a tool)."""

import asyncio

import pytest
from agent_framework import Agent

from tests.fakes import ScriptedClient
from utils.agent_middleware import CITATION_MARKERS, log_agent_replies, remove_citation_markers


def run(subagent_reply, concierge_reply="Done."):
    """The concierge calls the subagent once; returns what the concierge's model got and the concierge's reply."""
    subagent = Agent(
        client=ScriptedClient(subagent_reply), name="guide", middleware=[log_agent_replies, remove_citation_markers]
    )
    client = ScriptedClient([("guide", {"task": "Museums in Lisbon."})], concierge_reply)
    concierge = Agent(client=client, name="concierge", tools=[subagent.as_tool()], middleware=[remove_citation_markers])
    reply = asyncio.run(concierge.run("Lisbon")).text
    return client.tool_results[0], reply


def test_the_concierge_gets_the_subagents_reply_without_markers(capsys):
    seen, _ = run("Muzea:\n- MAAT: sztuka nowoczesna 【9:0†source】.\n- Gulbenkian【9:0†source】【9:3†source】 w parku.")
    assert seen == "Muzea:\n- MAAT: sztuka nowoczesna.\n- Gulbenkian w parku."
    # The middleware above it sees the cleaned reply too
    assert "†" not in capsys.readouterr().out


def test_the_concierges_own_reply_has_no_markers():
    _, reply = run("Found.", "Polecam MAAT 【6:0†source】 i Gulbenkian.")
    assert reply == "Polecam MAAT i Gulbenkian."


@pytest.mark.parametrize(
    "text",
    [
        "Muzeum [MAAT](https://www.maat.pt/en) – 11 € (2026)",
        "【東京】の美術館",
        "† 1755 earthquake memorial",
        "Open 9:00–18:00 [1]",
    ],
)
def test_normal_text_stays_as_it_is(text):
    assert run("Found.", text)[1] == text


def test_the_private_use_form_is_removed():
    assert CITATION_MARKERS.sub("", "Bangkok cite7:07:1.") == "Bangkok."
