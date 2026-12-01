"""Builds the token validator once the client IDs of the app registrations are known.

The IDs come from the environment (ENTRA_API_CLIENT_ID, ENTRA_SPA_CLIENT_ID) or, when empty, from the Key Vault
secrets ENTRA-API-CLIENT-ID / ENTRA-SPA-CLIENT-ID. Until the API registration exists, every protected endpoint
answers 503 AUTH_NOT_CONFIGURED (azure_app_config.md, section 11: travel-planner-api is not created yet).
"""

import asyncio
import time

from app.auth.token_validator import EntraTokenValidator
from app.core.errors import ErrorCode, ServiceUnavailableError
from app.core.settings import Settings
from app.services.registry import ServiceRegistry

# How long a missing configuration is remembered before Key Vault is asked again
NOT_CONFIGURED_RETRY_SECONDS = 60


class AuthProvider:
    def __init__(self, settings: Settings, registry: ServiceRegistry, validator: EntraTokenValidator | None = None):
        self.settings = settings
        self.registry = registry
        self._validator = validator
        self._api_client_id = settings.entra_api_client_id
        self._spa_client_id = settings.entra_spa_client_id
        self._checked_at: float | None = None
        self._lock = asyncio.Lock()

    async def client_ids(self) -> tuple[str | None, str | None]:
        """(API client ID, SPA client ID); a missing one is read from Key Vault at most once a minute."""
        if self._api_client_id and self._spa_client_id:
            return self._api_client_id, self._spa_client_id
        async with self._lock:
            recently = self._checked_at is not None and time.monotonic() - self._checked_at < NOT_CONFIGURED_RETRY_SECONDS
            if not recently:
                self._checked_at = time.monotonic()
                if not self._api_client_id:
                    self._api_client_id = await self.registry.get_optional_secret(self.settings.entra_api_client_id_secret)
                if not self._spa_client_id:
                    self._spa_client_id = await self.registry.get_optional_secret(self.settings.entra_spa_client_id_secret)
        return self._api_client_id, self._spa_client_id

    async def get_validator(self) -> EntraTokenValidator:
        if self._validator is not None:
            return self._validator
        api_client_id, _ = await self.client_ids()
        if not api_client_id:
            raise ServiceUnavailableError(
                "Sign-in is not configured on the server yet.", code=ErrorCode.AUTH_NOT_CONFIGURED
            )
        self._validator = EntraTokenValidator(
            tenant_id=self.settings.entra_tenant_id,
            issuer=self.settings.entra_issuer,
            jwks_uri=self.settings.entra_jwks_uri,
            api_client_id=api_client_id,
            required_scope=self.settings.entra_api_scope,
            leeway_seconds=self.settings.token_leeway_seconds,
        )
        return self._validator
