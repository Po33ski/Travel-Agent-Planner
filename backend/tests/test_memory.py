"""The memory endpoints (/memory and /forget of the console chat)."""

from tests.conftest import open_conversation, send


def seed(services):
    store = services.memory_store
    store.update_preferences("oid-alice", {"interests": ["museums"], "budget_level": "medium"})
    store.add_trips("oid-alice", [{"city": "Rome", "country": "Italy", "start_date": "2020-01-01", "end_date": "2020-01-03",
                                   "summary": "Old trip."}])
    store.add_trips("oid-alice", [{"city": "Oslo", "start_date": "bad-date"}])
    store.trips["oid-alice"].append({"id": "broken", "type": "trip", "created_at": "2020"})  # no city: left out
    store.add_trips("oid-bob", [{"city": "Paris"}])


def test_overview(client, services):
    seed(services)
    overview = client.get("/api/v1/memory").json()
    assert overview["preferences"]["interests"] == ["museums"]
    trips = {trip["city"]: trip for trip in overview["trips"]}
    assert set(trips) == {"Rome", "Oslo"}
    assert trips["Rome"]["status"] == "past"
    assert trips["Oslo"]["status"] == "unknown" and trips["Oslo"]["start_date"] is None
    assert overview["max_trips_in_note"] == 5


def test_delete_trip_only_own(client, services):
    seed(services)
    rome = next(trip for trip in client.get("/api/v1/memory").json()["trips"] if trip["city"] == "Rome")
    assert client.delete(f"/api/v1/memory/trips/{rome['id']}").json()["deleted_items"] == 1
    again = client.delete(f"/api/v1/memory/trips/{rome['id']}")
    assert again.status_code == 404 and again.json()["error"]["code"] == "TRIP_NOT_FOUND"

    bob_trip = services.memory_store.trips["oid-bob"][0]["id"]
    assert client.delete(f"/api/v1/memory/trips/{bob_trip}").status_code == 404
    assert len(services.memory_store.trips["oid-bob"]) == 1
    # The profile item can never be addressed as a trip
    assert client.delete("/api/v1/memory/trips/profile").status_code == 422


def test_clear_preferences_after_the_note_was_sent(client, services):
    seed(services)
    conversation_id = open_conversation(client)
    send(client, conversation_id, "Rome again")
    send(client, conversation_id, "and Florence")
    # The note went with the first message only
    agent = services.concierge_factory.agents[-1]
    assert len(agent.notes) == 1 and agent.notes[0].text.startswith("Travel history of this user:")
    response = client.delete("/api/v1/memory/preferences").json()
    assert response["applies_from_next_conversation"] is True
    assert services.memory_store.get_preferences("oid-alice") == {}


def test_forget_all_needs_confirmation(client, services):
    seed(services)
    conversation_id = open_conversation(client)
    send(client, conversation_id, "Rome")

    refused = client.delete("/api/v1/memory")
    assert refused.status_code == 400 and refused.json()["error"]["code"] == "CONFIRMATION_REQUIRED"

    deleted = client.delete("/api/v1/memory", params={"confirm": "true"}).json()
    assert deleted["deleted_items"] >= 3
    # The open conversation's turns are not saved either (as /forget all)
    assert client.post(f"/api/v1/conversations/{conversation_id}/end").json()["turns"] == 0
    assert services.memory_store.trips.get("oid-bob")
