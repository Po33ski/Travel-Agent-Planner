"""Health probes, the error envelope, request IDs, CORS and the readiness without Azure."""

from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.registry import ServiceRegistry
from tests.conftest import make_settings
from tests.fakes import evaluation_config


def test_liveness_and_readiness(client):
    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.get("/health/ready").status_code == 200


def test_every_response_has_request_id_and_security_headers(client):
    response = client.get("/health/live", headers={"X-Request-ID": "client-request-123"})
    assert response.headers["X-Request-ID"] == "client-request-123"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    # An unusable ID from the client is replaced
    assert client.get("/health/live", headers={"X-Request-ID": "bad id!"}).headers["X-Request-ID"] != "bad id!"


def test_unknown_route_uses_error_envelope(client):
    response = client.get("/api/v1/nope")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "NOT_FOUND"
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_validation_error_lists_fields_without_echoing_input(client):
    conversation_id = client.post("/api/v1/conversations").json()["conversation_id"]
    response = client.post(f"/api/v1/conversations/{conversation_id}/messages", json={"message": "   ", "extra": 1})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    fields = {detail["field"] for detail in error["details"]}
    assert "body.message" in fields and "body.extra" in fields
    assert "   " not in response.text


def test_bad_uuid_is_a_validation_error(client):
    response = client.get("/api/v1/conversations/not-a-uuid")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_unexpected_exception_becomes_500_with_cors_headers(app):
    router = APIRouter()

    @router.get("/boom")
    async def boom():
        raise RuntimeError("internal secret")

    app.include_router(router)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom", headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "internal secret" not in response.text
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_preflight_allows_the_front_end_only(client):
    allowed = client.options(
        "/api/v1/conversations",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST",
                 "Access-Control-Request-Headers": "authorization,content-type"},
    )
    assert allowed.status_code == 200
    denied = client.options(
        "/api/v1/conversations",
        headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in denied.headers


def test_without_azure_the_app_starts_and_reports_503():
    async def failing_builder():
        raise RuntimeError("no az login")

    config = evaluation_config()
    app = create_app(make_settings(), registry=ServiceRegistry(failing_builder), config=config)
    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        ready = client.get("/health/ready")
        assert ready.status_code == 503
        assert ready.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
        assert "no az login" not in ready.text


def test_docs_only_when_enabled():
    config = evaluation_config()
    registry = ServiceRegistry(None)
    with TestClient(create_app(make_settings(enable_docs=False), registry=registry, config=config)) as client:
        assert client.get("/openapi.json").status_code == 404
    with TestClient(create_app(make_settings(enable_docs=True), registry=registry, config=config)) as client:
        assert client.get("/openapi.json").status_code == 200
