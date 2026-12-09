"""Creates the Azure clients once per process: the CONFIGURATION and AUTHENTICATION parts of
execution/concierge_agent.py, plus the optional dictation (Azure AI Speech, key and region from Key Vault).

Locally DefaultAzureCredential uses the developer's az login; in Azure Container Apps the back end's managed
identity (roles: Key Vault Secrets User, Cosmos DB Built-in Data Contributor, Foundry User; azure_app_config.md,
section 8). Cosmos DB is opened with Entra ID, without the account key.
"""

import asyncio
import logging
import os
from typing import Any

from app.core.settings import Settings
from app.services.concierge_factory import CONCIERGE_AGENT_NAME, FoundryConciergeFactory
from app.services.registry import AzureServices, SecretReader, ServiceRegistry

logger = logging.getLogger(__name__)

# Key of observability.service_names in config.yaml
TRACING_SERVICE_KEY = "web_backend"
GOOGLE_API_KEY_ENV = "GOOGLE_API_KEY"
GOOGLE_API_KEY_SECRET = "GOOGLE-API-KEY"


def create_registry(settings: Settings, config: dict[str, Any]) -> ServiceRegistry:
    """The registry with the real Azure services. Creating the clients does not touch the network."""
    from azure.identity import DefaultAzureCredential
    from azure.keyvault.secrets import SecretClient

    from classes.secret_manager_services import SecretManager

    credential = DefaultAzureCredential()
    secret_client = SecretClient(vault_url=settings.key_vault_url, credential=credential)
    # Required settings go through SecretManager (cache, as in the scripts)
    read_secret = SecretManager(secret_client).get_secret

    async def build() -> AzureServices:
        return await build_azure_services(settings, config, credential, read_secret)

    # Optional secrets (client IDs of app registrations that may not exist yet) are read without SecretManager,
    # which prints a missing secret as an ERROR
    def read_optional_secret(name: str) -> str:
        return secret_client.get_secret(name).value

    return ServiceRegistry(build, read_optional_secret)


async def build_azure_services(
    settings: Settings, config: dict[str, Any], credential: Any, read_secret: SecretReader
) -> AzureServices:
    from agent_framework.foundry import FoundryAgent, FoundryChatClient
    from azure.ai.projects.aio import AIProjectClient
    from azure.identity.aio import DefaultAzureCredential as AsyncDefaultAzureCredential

    from classes.memory_extraction_services import MemoryExtractor
    from classes.scope_guard_services import ScopeGuard
    from utils.observability import enable_tracing

    def connect() -> tuple[Any, str, str, str]:
        from azure.cosmos import CosmosClient

        from classes.user_memory_services import UserMemoryStore

        _ensure_google_api_key(read_secret)

        cosmos_client = CosmosClient(url=read_secret("COSMOSDB-ENDPOINT"), credential=credential)
        database = cosmos_client.get_database_client(read_secret("COSMOSDB-DATABASE-NAME"))
        memory_container = database.get_container_client(read_secret("COSMOSDB-MEMORY-CONTAINER-NAME"))
        fine_tuning_container = database.get_container_client(read_secret("COSMOSDB-FINETUNING-CONTAINER-NAME"))
        # Fail at start-up, not at the first user, when the containers or the data-plane role are missing
        memory_container.read()
        fine_tuning_container.read()
        logger.info("Connected to Cosmos DB (memory and fine-tuning containers)")

        store = UserMemoryStore(memory_container, fine_tuning_container, config)
        return (
            store,
            read_secret("PROJECT-ENDPOINT"),
            read_secret(config["scope_guard"]["model_secret"]),
            read_secret(config["concierge_memory"]["model_secret"]),
        )

    memory_store, endpoint, scope_model, memory_model = await asyncio.to_thread(connect)
    speech_to_text = await asyncio.to_thread(_create_speech_to_text, settings, read_secret)

    # A small model checks every message before the concierge runs
    scope_guard = ScopeGuard(
        FoundryChatClient(project_endpoint=endpoint, model=scope_model, credential=credential), config
    )
    # A small model proposes at the end of a conversation what to remember for the next trips
    memory_extractor = MemoryExtractor(
        FoundryChatClient(project_endpoint=endpoint, model=memory_model, credential=credential), config
    )

    # One project client (async) for all FoundryAgent objects of all conversations
    async_credential = AsyncDefaultAzureCredential()
    project_client = AIProjectClient(endpoint=endpoint, credential=async_credential)

    # Once per process: covers the concierge, the subagents and their tool calls. Never stops the start.
    if TRACING_SERVICE_KEY in config["observability"].get("service_names", {}):
        await enable_tracing(
            FoundryAgent(project_client=project_client, agent_name=CONCIERGE_AGENT_NAME), config, TRACING_SERVICE_KEY
        )
    else:
        logger.warning("observability.service_names.%s is missing in config.yaml: no tracing", TRACING_SERVICE_KEY)

    async def close_project_client() -> None:
        await project_client.close()
        await async_credential.close()

    return AzureServices(
        memory_store=memory_store,
        scope_guard=scope_guard,
        memory_extractor=memory_extractor,
        concierge_factory=FoundryConciergeFactory(project_client),
        config=config,
        closers=[close_project_client],
        speech_to_text=speech_to_text,
    )


def _create_speech_to_text(settings: Settings, read_secret: SecretReader) -> Any:
    """The dictation service (Azure AI Speech), or None. Optional: without it the chat works and the microphone
    is hidden (GET /speech/config answers enabled=false).
    """
    if not settings.speech_to_text_enabled:
        logger.info("Dictation is turned off (SPEECH_TO_TEXT_ENABLED=false)")
        return None
    from classes.speech_to_text_services import KEY_SECRET, REGION_SECRET, SpeechToTextService

    try:
        service = SpeechToTextService.from_key_vault(
            read_secret,
            timeout_seconds=settings.speech_timeout_seconds,
            max_audio_seconds=settings.max_audio_seconds,
        )
    except Exception as error:
        logger.warning(
            "Dictation is off: the Key Vault secrets %s / %s could not be read: %s", KEY_SECRET, REGION_SECRET, error
        )
        return None
    logger.info("Dictation is on (Azure AI Speech, REST API for short audio)")
    return service


def _ensure_google_api_key(read_secret: SecretReader) -> None:
    """search_hotels_google_maps reads GOOGLE_API_KEY from the environment; take it from Key Vault when missing."""
    if os.environ.get(GOOGLE_API_KEY_ENV):
        return
    try:
        os.environ[GOOGLE_API_KEY_ENV] = read_secret(GOOGLE_API_KEY_SECRET)
        logger.info("GOOGLE_API_KEY taken from the Key Vault secret %s", GOOGLE_API_KEY_SECRET)
    except Exception as error:
        # The hotel tool then answers "not configured" and the hotel subagent reports it; the chat still works
        logger.warning("GOOGLE_API_KEY is not set and %s could not be read: %s", GOOGLE_API_KEY_SECRET, error)
