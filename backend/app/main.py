"""FastAPI application of the Travel Planner web back end.

Run locally (from web_app/backend, with the project venv):
    uvicorn app.main:create_app --factory --reload --port 8000

A factory instead of a module-level `app`: importing this module (tests, tools) does not read the settings or
connect to Azure.
"""

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.v1 import api_router
from app.auth.provider import AuthProvider
from app.core.exception_handlers import register_exception_handlers
from app.core.logging_config import setup_logging
from app.core.middleware import RequestContextMiddleware
from app.core.request_context import REQUEST_ID_HEADER
from app.core.settings import Settings, export_process_environment, get_settings, load_app_config
from app.services.conversation_manager import ConversationManager
from app.services.dictation import DictationService
from app.services.proposals import ProposalStore
from app.services.registry import ServiceRegistry

logger = logging.getLogger(__name__)

API_DESCRIPTION = """
Back end of the Travel Planner: a chat with the concierge agent (Azure AI Foundry) and its four specialists,
the user's long-term memory in Cosmos DB and sign-in with Microsoft Entra External ID.

Every error has the shape `{"error": {"code", "message", "request_id", "details"}}`; the chat stream sends the
same body in an `error` event.
"""


def create_app(
    settings: Settings | None = None,
    *,
    registry: ServiceRegistry | None = None,
    config: dict[str, Any] | None = None,
) -> FastAPI:
    """Build the app. Tests pass their own settings, registry (fake services) and config."""
    settings = settings or get_settings()
    setup_logging(settings.log_level)
    export_process_environment(settings)
    config = config if config is not None else load_app_config(settings.config_path)

    if registry is None:
        from app.services.azure_services import create_registry

        registry = create_registry(settings, config)

    proposals = ProposalStore(settings.proposal_ttl_minutes)
    conversations = ConversationManager(settings, registry, proposals)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.auth_dev_bypass:
            logger.warning("AUTH_DEV_BYPASS is on: requests are accepted without a token (development only)")
        # Not fatal: without Azure the app still answers the liveness probe and reports 503 elsewhere
        await registry.initialize()
        conversations.start()
        try:
            yield
        finally:
            await conversations.shutdown()
            await registry.close()

    app = FastAPI(
        title="Travel Planner API",
        version="1.0.0",
        description=API_DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )
    app.state.settings = settings
    app.state.config = config
    app.state.registry = registry
    app.state.proposals = proposals
    app.state.conversations = conversations
    app.state.dictation = DictationService(settings)
    app.state.auth_provider = AuthProvider(settings, registry)

    register_exception_handlers(app)
    # Order matters: the middleware added last runs first. RequestContextMiddleware runs inside CORS, so the
    # 500 response it builds for an unexpected error still has the CORS headers and the browser can read it.
    app.add_middleware(RequestContextMiddleware, expose_error_details=settings.expose_error_details)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        # Bearer tokens, no cookies
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER, "X-Dev-User", "X-Dev-Roles", "Last-Event-ID"],
        expose_headers=[REQUEST_ID_HEADER, "Retry-After"],
        max_age=600,
    )

    app.include_router(health_router)
    app.include_router(api_router)
    _add_stream_event_schemas(app)
    return app


def _add_stream_event_schemas(app: FastAPI) -> None:
    """Put the chat stream events into the OpenAPI components (as StreamEvent), so the front end can generate its
    types from /openapi.json; a text/event-stream response has no response model FastAPI could document.
    """
    build_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema
        schema = build_openapi()
        from pydantic import TypeAdapter

        from app.schemas.chat import StreamEvent

        event_schema = TypeAdapter(StreamEvent).json_schema(ref_template="#/components/schemas/{model}")
        components = schema.setdefault("components", {}).setdefault("schemas", {})
        for name, definition in event_schema.pop("$defs", {}).items():
            components.setdefault(name, definition)
        components["StreamEvent"] = event_schema
        return schema

    app.openapi = openapi  # type: ignore[method-assign]