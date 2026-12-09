"""The Azure services the API needs, created once and shared by all requests.

The app starts even when Azure is not reachable (no az login, no managed identity yet, Key Vault down): the
liveness probe answers, the readiness probe and the API return 503 SERVICE_UNAVAILABLE, and the next request
after RETRY_AFTER_FAILURE_SECONDS tries again.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.errors import ServiceUnavailableError

logger = logging.getLogger(__name__)

RETRY_AFTER_FAILURE_SECONDS = 30


class ConciergeFactory(Protocol):
    """Creates the concierge agent of one conversation (app/services/concierge_factory.py)."""

    def create(self, hooks: Any, memory_provider: Any) -> Any: ...


@dataclass
class AzureServices:
    memory_store: Any  # classes.user_memory_services.UserMemoryStore
    scope_guard: Any  # classes.scope_guard_services.ScopeGuard
    memory_extractor: Any  # classes.memory_extraction_services.MemoryExtractor
    concierge_factory: ConciergeFactory
    config: dict[str, Any]
    closers: list[Callable[[], Awaitable[None]]] = field(default_factory=list)
    # classes.speech_to_text_services.SpeechToTextService; None when dictation is not configured or turned off
    speech_to_text: Any = None


ServicesBuilder = Callable[[], Awaitable[AzureServices]]
# Reads one Key Vault secret (blocking); raises azure.core.exceptions.ResourceNotFoundError when it does not exist
SecretReader = Callable[[str], str]


class ServiceRegistry:
    def __init__(self, builder: ServicesBuilder | None, secret_reader: SecretReader | None = None):
        self._builder = builder
        self._secret_reader = secret_reader
        self._services: AzureServices | None = None
        self._last_error: str | None = None
        self._failed_at: float | None = None
        self._lock = asyncio.Lock()

    @property
    def ready(self) -> bool:
        return self._services is not None

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def set_services(self, services: AzureServices) -> None:
        """Use ready-made services (tests)."""
        self._services = services
        self._last_error = None

    async def initialize(self) -> bool:
        """Create the services; returns False (and remembers the error) when that fails."""
        async with self._lock:
            if self._services is not None:
                return True
            if self._builder is None:
                self._last_error = "No service builder configured."
                return False
            try:
                self._services = await self._builder()
                self._last_error = None
                self._failed_at = None
                logger.info("Azure services are ready.")
                return True
            except Exception as error:
                self._failed_at = time.monotonic()
                self._last_error = f"{type(error).__name__}: {error}"
                logger.error("Azure services could not be created: %s", self._last_error)
                return False

    async def get(self) -> AzureServices:
        if self._services is not None:
            return self._services
        waited = None if self._failed_at is None else time.monotonic() - self._failed_at
        if waited is None or waited >= RETRY_AFTER_FAILURE_SECONDS:
            if await self.initialize():
                return self._services  # type: ignore[return-value]
        raise ServiceUnavailableError()

    async def get_optional_secret(self, name: str) -> str | None:
        """A Key Vault secret, or None when it does not exist. Other Key Vault errors are raised as 503."""
        if self._secret_reader is None:
            return None
        from azure.core.exceptions import ResourceNotFoundError

        try:
            return await asyncio.to_thread(self._secret_reader, name)
        except ResourceNotFoundError:
            return None
        except Exception as error:
            logger.error("Key Vault secret %s could not be read: %s", name, error)
            raise ServiceUnavailableError()

    async def close(self) -> None:
        if self._services is None:
            return
        for close in self._services.closers:
            try:
                await close()
            except Exception as error:
                logger.warning("Closing a client failed: %s", error)
        self._services = None
