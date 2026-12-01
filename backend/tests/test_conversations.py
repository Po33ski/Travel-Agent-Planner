"""The chat flow with a fake concierge: streams, questions, panels, errors, ending and memory proposals."""

import threading

import httpx

from app.auth.dependencies import get_current_user
from tests.conftest import BOB, iter_events, open_conversation, read_events, send


def types(events):
    return [event["event"] for event in events]


def test_normal_turn_streams_events_and_is_saved(client, services):
    conversation_id = open_conversation(client)
    events = send(client, conversation_id, "Plan three days in Rome")
    assert types(events) == ["turn_started", "status", "status", "reply", "done"]
    assert [event["id"] for event in events] == ["1", "2", "3", "4", "5"]
    reply = events[3]["data"]
    assert reply["kind"] == "answer" and reply["text"] == "Here is a plan for: Plan three days in Rome"
    assert events[-1]["data"]["status"] == "completed"

    # The concierge got the date line, the saved turn keeps the message as typed
    agent = services.concierge_factory.agents[0]
    assert agent.messages[0].startswith("Today's date:")
    status = client.get(f"/api/v1/conversations/{conversation_id}").json()
    assert status["turns"] == 1 and status["busy"] is False

    # The scope guard gets the previous reply with the next message
    send(client, conversation_id, "and the weather?")
    assert services.scope_guard.previous_replies[-1] == reply["text"]


def test_out_of_scope_message_is_refused_and_not_saved(client, services):
    conversation_id = open_conversation(client)
    events = send(client, conversation_id, "Write me a Python script")
    reply = next(event["data"] for event in events if event["event"] == "reply")
    assert reply["kind"] == "out_of_scope"
    assert services.concierge_factory.agents[0].messages == []
    assert client.get(f"/api/v1/conversations/{conversation_id}").json()["turns"] == 0


def test_panels_are_validated_and_hotels_marked(client):
    conversation_id = open_conversation(client)
    events = send(client, conversation_id, "Find hotels in Rome")
    panels = [event["data"]["panel"] for event in events if event["event"] == "panel"]
    assert [panel["kind"] for panel in panels] == ["hotels", "weather"]
    reply = next(event["data"] for event in events if event["event"] == "reply")
    hotels = reply["panels"][0]["hotels"]
    assert [(hotel["name"], hotel["recommended"]) for hotel in hotels] == [
        ("Hotel Quiet Garden", True),
        ("Hotel Busy Square", False),
    ]
    assert hotels[0]["google_maps_url"] is None
    # The broken weather result is reported, not shown and not fatal
    assert reply["warnings"] == ["PANEL_DATA_INVALID"]


def test_errors_are_stream_events(client):
    conversation_id = open_conversation(client)
    for message, code in [
        ("boom", "AGENT_FAILED"),
        ("empty answer please", "AGENT_EMPTY_REPLY"),
        ("filtered words", "CONTENT_FILTERED"),
    ]:
        events = send(client, conversation_id, message)
        assert types(events)[-2:] == ["error", "done"], message
        error = events[-2]["data"]["error"]
        assert error["code"] == code
        assert error["request_id"]
        assert "secret internal detail" not in str(error)
        assert events[-1]["data"]["status"] == "failed"
    assert client.get(f"/api/v1/conversations/{conversation_id}").json()["turns"] == 0


def test_refusal_by_the_concierge_is_not_saved(client):
    conversation_id = open_conversation(client)
    reply = next(e["data"] for e in send(client, conversation_id, "please refuse") if e["event"] == "reply")
    assert reply["kind"] == "out_of_scope"
    assert client.get(f"/api/v1/conversations/{conversation_id}").json()["turns"] == 0


def test_subagent_question_is_answered_from_the_browser(live_server):
    client = httpx.Client(base_url=live_server, timeout=10)
    conversation_id = open_conversation(client)
    with client.stream("POST", f"/api/v1/conversations/{conversation_id}/messages", json={"message": "ask me"}) as response:
        events = []
        for event in iter_events(response):
            events.append(event)
            if event["event"] == "question":
                question = event["data"]
                assert question["specialist"] == "hotel" and question["question"] == "Quiet or central?"
                status = client.get(f"/api/v1/conversations/{conversation_id}").json()
                assert status["busy"] is True and status["pending_questions"][0]["question_id"] == question["question_id"]
                answer = client.post(
                    f"/api/v1/conversations/{conversation_id}/questions/{question['question_id']}/answer",
                    json={"answer": "Quiet, please"},
                )
                assert answer.status_code == 204
    closed = next(event["data"] for event in events if event["event"] == "question_closed")
    assert closed["reason"] == "answered"
    reply = next(event["data"] for event in events if event["event"] == "reply")
    assert "Quiet, please" in reply["text"]
    # Answering again: the question is closed
    again = client.post(
        f"/api/v1/conversations/{conversation_id}/questions/{closed['question_id']}/answer", json={"answer": "x"}
    )
    assert again.json()["error"]["code"] == "QUESTION_NOT_FOUND"


def test_unanswered_question_expires(app, services):
    from fastapi.testclient import TestClient

    from tests.conftest import make_settings

    app.state.conversations.settings = make_settings(question_timeout_seconds=0.2)
    with TestClient(app) as client:
        conversation_id = open_conversation(client)
        events = send(client, conversation_id, "ask me")
    closed = next(event["data"] for event in events if event["event"] == "question_closed")
    assert closed["reason"] == "expired"
    reply = next(event["data"] for event in events if event["event"] == "reply")
    assert "skipped" in reply["text"]


def test_busy_conversation_and_cancel(live_server):
    client = httpx.Client(base_url=live_server, timeout=10)
    conversation_id = open_conversation(client)
    started = threading.Event()
    result: dict = {}

    def slow_turn():
        with httpx.Client(base_url=live_server, timeout=10).stream(
            "POST", f"/api/v1/conversations/{conversation_id}/messages", json={"message": "slow please"}
        ) as response:
            for event in iter_events(response):
                if event["event"] == "turn_started":
                    result["turn_id"] = event["data"]["turn_id"]
                    started.set()
                result.setdefault("events", []).append(event)

    thread = threading.Thread(target=slow_turn)
    thread.start()
    assert started.wait(5)

    busy = client.post(f"/api/v1/conversations/{conversation_id}/messages", json={"message": "hello"})
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "CONVERSATION_BUSY"
    ending = client.post(f"/api/v1/conversations/{conversation_id}/end")
    assert ending.status_code == 409

    # Reconnect to the running turn from the start, then cancel it
    cancel = client.post(f"/api/v1/conversations/{conversation_id}/turns/{result['turn_id']}/cancel")
    assert cancel.status_code == 204
    thread.join(5)
    assert result["events"][-1]["event"] == "done"
    assert result["events"][-1]["data"]["status"] == "cancelled"

    with client.stream(
        "GET", f"/api/v1/conversations/{conversation_id}/turns/{result['turn_id']}/events", params={"after": 1}
    ) as replay:
        replayed = read_events(replay)
    assert replayed[0]["id"] == "2" and replayed[-1]["event"] == "done"


def test_conversation_limit_and_other_users(app, client):
    ids = [open_conversation(client) for _ in range(3)]
    limit = client.post("/api/v1/conversations")
    assert limit.status_code == 409 and limit.json()["error"]["code"] == "CONVERSATION_LIMIT"

    app.dependency_overrides[get_current_user] = lambda: BOB
    other = client.get(f"/api/v1/conversations/{ids[0]}")
    assert other.status_code == 404 and other.json()["error"]["code"] == "CONVERSATION_NOT_FOUND"
    assert client.delete(f"/api/v1/conversations/{ids[0]}").status_code == 404


def test_message_length_and_rate_limit(app, client):
    conversation_id = open_conversation(client)
    too_long = client.post(f"/api/v1/conversations/{conversation_id}/messages", json={"message": "a" * 4001})
    assert too_long.status_code == 422

    app.state.conversations._rate_limiter.limit = 1
    send(client, conversation_id, "first")
    limited = client.post(f"/api/v1/conversations/{conversation_id}/messages", json={"message": "second"})
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "RATE_LIMITED"
    assert int(limited.headers["Retry-After"]) >= 1


def test_end_saves_and_proposal_is_accepted(client, services):
    store = services.memory_store
    conversation_id = open_conversation(client)
    send(client, conversation_id, "Three days in Rome")

    ended = client.post(f"/api/v1/conversations/{conversation_id}/end").json()
    assert ended["turns"] == 1 and ended["saved_for_fine_tuning"] is True
    messages = store.fine_tuning["oid-alice"][0]
    assert [message["role"] for message in messages] == ["system", "user", "assistant"]
    proposal = ended["proposal"]
    assert [trip["city"] for trip in proposal["trips"]] == ["Rome", "Florence"]
    # The conversation is closed now
    assert client.get(f"/api/v1/conversations/{conversation_id}").status_code == 404

    accepted = client.post(
        f"/api/v1/memory/proposals/{proposal['proposal_id']}/accept", json={"trip_indexes": [0]}
    ).json()
    assert accepted == {"profile_updated": True, "saved_trips": 1, "applies_from_next_conversation": False}
    assert store.get_preferences("oid-alice")["citizenship"] == "Polish"
    assert [trip["city"] for trip in store.list_trips("oid-alice")] == ["Rome"]
    assert store.list_trips("oid-alice")[0]["conversation_id"].startswith("conv_")
    # A proposal can be used once
    again = client.post(f"/api/v1/memory/proposals/{proposal['proposal_id']}/accept", json={})
    assert again.status_code == 404 and again.json()["error"]["code"] == "PROPOSAL_NOT_FOUND"

    # The next conversation loads the memory
    assert client.post("/api/v1/conversations").json()["memory_loaded"] is True


def test_proposal_of_another_user_and_rejection(app, client):
    conversation_id = open_conversation(client)
    send(client, conversation_id, "Rome trip")
    proposal_id = client.post(f"/api/v1/conversations/{conversation_id}/end").json()["proposal"]["proposal_id"]

    app.dependency_overrides[get_current_user] = lambda: BOB
    assert client.post(f"/api/v1/memory/proposals/{proposal_id}/accept", json={}).status_code == 404

    from tests.conftest import ALICE

    app.dependency_overrides[get_current_user] = lambda: ALICE
    bad_index = client.post(f"/api/v1/memory/proposals/{proposal_id}/accept", json={"trip_indexes": [7]})
    assert bad_index.status_code == 400
    assert client.delete(f"/api/v1/memory/proposals/{proposal_id}").status_code == 204
    assert client.delete(f"/api/v1/memory/proposals/{proposal_id}").status_code == 404


def test_end_without_turns_and_empty_proposal(client):
    conversation_id = open_conversation(client)
    assert client.post(f"/api/v1/conversations/{conversation_id}/end").json()["proposal"] is None

    conversation_id = open_conversation(client)
    send(client, conversation_id, "nothing to remember here")
    ended = client.post(f"/api/v1/conversations/{conversation_id}/end").json()
    assert ended["proposal"] is None and ended["memory_extraction_failed"] is False


def test_discard_saves_nothing(client, services):
    conversation_id = open_conversation(client)
    send(client, conversation_id, "Rome")
    assert client.delete(f"/api/v1/conversations/{conversation_id}").status_code == 204
    assert services.memory_store.count_fine_tuning_records("oid-alice") == 0


def test_idle_conversations_are_ended_and_saved(app, client, services):
    from datetime import timedelta

    conversation_id = open_conversation(client)
    send(client, conversation_id, "Rome")
    manager = app.state.conversations
    runtime = next(iter(manager._conversations.values()))
    runtime.last_activity_at -= timedelta(minutes=manager.settings.conversation_idle_minutes + 1)
    # The sweeper runs in the app's event loop
    client.portal.call(manager.sweep)
    assert client.get(f"/api/v1/conversations/{conversation_id}").status_code == 404
    assert services.memory_store.count_fine_tuning_records("oid-alice") == 1
