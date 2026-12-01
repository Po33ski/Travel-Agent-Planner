import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.models import AuthenticatedUser
from app.core.settings import Settings
from app.main import create_app
from app.services.registry import AzureServices, ServiceRegistry
from tests.fakes import (
    FakeConciergeFactory,
    FakeMemoryExtractor,
    FakeMemoryStore,
    FakeScopeGuard,
    evaluation_config,
)

ALICE = AuthenticatedUser(user_id="oid-alice", tenant_id="tenant", name="Alice", username="alice@example.com",
                          roles=("Traveler",), scopes=("access_as_user",))
BOB = AuthenticatedUser(user_id="oid-bob", tenant_id="tenant", name="Bob", username="bob@example.com",
                        scopes=("access_as_user",))


def make_settings(**overrides) -> Settings:
    values = {
        "app_env": "test",
        "question_timeout_seconds": 5,
        "agent_turn_timeout_seconds": 10,
        "messages_per_minute": 50,
        "sse_heartbeat_seconds": 1,
        **overrides,
    }
    return Settings(_env_file=None, **values)


@pytest.fixture
def services() -> AzureServices:
    config = evaluation_config()
    return AzureServices(
        memory_store=FakeMemoryStore(),
        scope_guard=FakeScopeGuard(),
        memory_extractor=FakeMemoryExtractor(),
        concierge_factory=FakeConciergeFactory(),
        config=config,
    )


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
def app(settings, services):
    registry = ServiceRegistry(builder=None)
    registry.set_services(services)
    application = create_app(settings, registry=registry, config=services.config)
    application.dependency_overrides[get_current_user] = lambda: ALICE
    return application


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def live_server(app) -> Iterator[str]:
    """The app on a real uvicorn server in a thread; yields its base URL.

    TestClient reads a streaming response to the end before returning it, so a test that must act while the
    stream is open (answer a question, cancel a turn) needs real HTTP. It also shows that nothing buffers the
    event stream.
    """
    import socket
    import threading
    import time

    import uvicorn

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="on"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started, "uvicorn did not start"
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(10)
        sock.close()


def iter_events(response) -> Iterator[dict]:
    """The events of a text/event-stream response, one at a time, as they arrive."""
    current: dict = {}
    for line in response.iter_lines():
        if not line:
            if current:
                current["data"] = json.loads(current["data"])
                yield current
                current = {}
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(": ")
        current[field] = value


def read_events(response) -> list[dict]:
    """Parse a text/event-stream response into [{"id", "event", "data"}]."""
    return list(iter_events(response))


def send(client: TestClient, conversation_id: str, message: str) -> list[dict]:
    with client.stream("POST", f"/api/v1/conversations/{conversation_id}/messages", json={"message": message}) as response:
        assert response.status_code == 200, response.read()
        assert response.headers["content-type"].startswith("text/event-stream")
        return read_events(response)


def open_conversation(client: TestClient) -> str:
    response = client.post("/api/v1/conversations")
    assert response.status_code == 201, response.text
    return response.json()["conversation_id"]
