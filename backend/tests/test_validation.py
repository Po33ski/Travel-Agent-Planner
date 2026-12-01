"""Validation of the concierge's replies and of the tool data for the side panels."""

from types import SimpleNamespace

import pytest

from app.core.errors import AgentError, ErrorCode
from app.schemas.panels import build_hotels_panel, build_weather_panel, mark_recommended_hotels, safe_url
from app.services.conversation import tool_result_to_json
from app.services.reply_validation import validate_concierge_reply
from tests.fakes import HOTEL_RESULT, REFUSAL, WEATHER_RESULT


def check(text, blocked=False, finish_reason="stop", max_words=500):
    return validate_concierge_reply(
        SimpleNamespace(text=text, finish_reason=finish_reason),
        blocked=blocked,
        refusal=REFUSAL,
        max_chars=20000,
        max_words=max_words,
    )


def test_normal_reply():
    reply = check("  Day 1: Colosseum.\x00  ")
    assert reply.text == "Day 1: Colosseum."
    assert reply.kind == "answer"
    assert reply.warnings == []


@pytest.mark.parametrize(
    ("text", "blocked", "code"),
    [
        ("", False, ErrorCode.AGENT_EMPTY_REPLY),
        (None, False, ErrorCode.AGENT_EMPTY_REPLY),
        ("   \n ", False, ErrorCode.AGENT_EMPTY_REPLY),
        ("I'm sorry, but I cannot assist with that request.", True, ErrorCode.AGENT_REPLY_BLOCKED),
        ("x" * 20001, False, ErrorCode.AGENT_INVALID_REPLY),
        (12345, False, ErrorCode.AGENT_INVALID_REPLY),
    ],
)
def test_unusable_replies_raise(text, blocked, code):
    with pytest.raises(AgentError) as error:
        check(text, blocked=blocked)
    assert error.value.code == code


def test_refusal_is_out_of_scope():
    assert check(REFUSAL.upper()).kind == "out_of_scope"


def test_warnings():
    reply = check("word " * 20, max_words=10, finish_reason="length")
    assert reply.warnings == ["WORD_LIMIT_EXCEEDED", "REPLY_TRUNCATED"]


def test_hotels_panel_validates_and_sanitizes():
    panel = build_hotels_panel({"city": "Rome"}, HOTEL_RESULT)
    assert [hotel.name for hotel in panel.hotels] == ["Hotel Quiet Garden", "Hotel Busy Square"]
    first = panel.hotels[0]
    assert first.website == "https://quiet.example.com"
    assert first.google_maps_url is None  # javascript: link dropped
    mark_recommended_hotels([panel], "I recommend hotel quiet  garden.")
    assert [hotel.recommended for hotel in panel.hotels] == [True, False]


def test_tool_errors_give_no_panel():
    assert build_hotels_panel({"city": "Rome"}, {"error": "No hotel results found."}) is None
    assert build_weather_panel({"location": "Rome"}, {"error": "City not found."}) is None


def test_weather_panel_maps_visual_crossing_fields():
    panel = build_weather_panel({"location": "Rome"}, WEATHER_RESULT)
    day = panel.days[0].model_dump(mode="json")
    assert day["date"] == "2026-11-05"
    assert day["temp_max"] == 19.2 and day["precip_probability"] == 20 and day["precip_types"] == []
    assert panel.resolved_address == "Roma, Lazio, Italia"


def test_broken_weather_data_raises():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        build_weather_panel({"location": "Rome"}, {"days": [{"datetime": "not a date"}]})
    with pytest.raises(ValidationError):
        build_weather_panel({"location": "Rome"}, {"days": []})


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://a.example.com/x", "https://a.example.com/x"),
        ("http://a.example.com", "http://a.example.com"),
        ("javascript:alert(1)", None),
        ("data:text/html,hi", None),
        ("//no-scheme.example.com", None),
        (42, None),
    ],
)
def test_safe_url(url, expected):
    assert safe_url(url) == expected


def test_tool_result_to_json():
    from agent_framework import Content

    assert tool_result_to_json([Content.from_text('{"a": 1}')]) == {"a": 1}
    assert tool_result_to_json({"a": 1}) == {"a": 1}
    assert tool_result_to_json('{"a": 2}') == {"a": 2}
    assert tool_result_to_json([]) is None
