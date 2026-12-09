"""Settings of the back end.

Two sources:
- Environment variables (or backend/.env for local runs): what differs per environment, such as KEY_VAULT_URL,
  the allowed front-end origins and the client IDs of the app registrations. Read by pydantic-settings.
- config.yaml in the web_app root: the behaviour shared with the console chat (scope guard, memory extraction,
  Cosmos DB TTLs, tracing). Read by load_app_config().

Keys and connection details stay in Key Vault, as in the rest of the project.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app import BACKEND_DIR, PROJECT_ROOT

# Sections of config.yaml the back end reads; a missing one stops the start with a clear message
REQUIRED_CONFIG_SECTIONS = ("cosmos", "concierge_memory", "scope_guard", "observability", "evaluation")


class Settings(BaseSettings):
    """Environment settings. Every field can be set as an environment variable with the same name in capitals."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- runtime
    app_env: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # The only setting needed to reach Azure; everything else is a Key Vault secret
    key_vault_url: str | None = None
    # The hotel tool reads GOOGLE_API_KEY from the environment (classes/google_services.py). When it is not set,
    # the back end reads the Key Vault secret GOOGLE-API-KEY at start-up and puts it into the environment.
    google_api_key: SecretStr | None = None
    config_path: Path = PROJECT_ROOT / "config.yaml"
    # Origins of the front end (Vite dev server by default)
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    # Swagger UI and the OpenAPI document; on by default in development only
    enable_docs: bool | None = None
    # Adds the exception type to error responses; never in production
    expose_error_details: bool = False

    # --- Microsoft Entra External ID (azure_app_config.md, section 6)
    entra_tenant_id: str = "488675e0-3165-4a5e-b342-a3b2d327581b"
    entra_tenant_subdomain: str = "travelplannercustomers"
    # Application (client) IDs of the app registrations travel-planner-api and travel-planner-web. Not secrets.
    # When empty, they are read from the Key Vault secrets named below.
    entra_api_client_id: str | None = None
    entra_spa_client_id: str | None = None
    entra_api_client_id_secret: str = "ENTRA-API-CLIENT-ID"
    entra_spa_client_id_secret: str = "ENTRA-SPA-CLIENT-ID"
    # Delegated scope the front end requests (Expose an API on travel-planner-api)
    entra_api_scope: str = "access_as_user"
    token_leeway_seconds: int = Field(60, ge=0, le=300)
    # Local development before the app registrations exist: the back end accepts the header X-Dev-User instead
    # of a token. Allowed only with APP_ENV=development (checked below).
    auth_dev_bypass: bool = False

    # --- limits
    max_message_chars: int = Field(4000, ge=1, le=20000)
    max_answer_chars: int = Field(1000, ge=1, le=10000)
    # Sanity limit of one concierge reply; a longer reply is treated as broken
    max_reply_chars: int = Field(20000, ge=1000)
    agent_turn_timeout_seconds: float = Field(600, gt=0)
    question_timeout_seconds: float = Field(180, gt=0)
    conversation_idle_minutes: int = Field(60, ge=1)
    max_conversations_per_user: int = Field(3, ge=1)
    messages_per_minute: int = Field(10, ge=1)
    proposal_ttl_minutes: int = Field(30, ge=1)
    sse_heartbeat_seconds: float = Field(15, gt=0)

    # --- dictation (speech to text, Azure AI Speech; classes/speech_to_text_services.py)
    # false hides the microphone (e.g. when the free tier's monthly hours are used up), without touching Key Vault
    speech_to_text_enabled: bool = True
    # The REST API for short audio takes at most 60 seconds
    max_audio_seconds: int = Field(60, ge=5, le=60)
    # Every recording uses paid (or the free tier's limited) audio minutes
    transcriptions_per_minute: int = Field(6, ge=1)
    # Recordings sent to Speech at the same time. The free tier (F0) serves one; S0 serves up to 100.
    speech_max_concurrent: int = Field(1, ge=1, le=100)
    # How long a recording waits for a free slot before the answer is SPEECH_BUSY
    speech_queue_seconds: float = Field(15, gt=0)
    speech_timeout_seconds: float = Field(30, gt=0)

    @model_validator(mode="after")
    def _check_consistency(self) -> "Settings":
        if self.auth_dev_bypass and self.app_env != "development":
            raise ValueError("AUTH_DEV_BYPASS=true is allowed only with APP_ENV=development")
        if self.app_env == "production" and self.expose_error_details:
            raise ValueError("EXPOSE_ERROR_DETAILS=true is not allowed with APP_ENV=production")
        if self.app_env != "test" and not self.key_vault_url:
            raise ValueError("KEY_VAULT_URL is required (set it in the environment or in backend/.env)")
        return self

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    @property
    def docs_enabled(self) -> bool:
        return self.is_development if self.enable_docs is None else self.enable_docs

    @property
    def entra_authority(self) -> str:
        """Authority for MSAL.js in the front end: https://<subdomain>.ciamlogin.com/"""
        return f"https://{self.entra_tenant_subdomain}.ciamlogin.com/"

    @property
    def entra_issuer(self) -> str:
        """Issuer of v2.0 tokens of the external tenant (azure_app_config.md, section 6)."""
        return f"https://{self.entra_tenant_id}.ciamlogin.com/{self.entra_tenant_id}/v2.0"

    @property
    def entra_known_authorities(self) -> list[str]:
        """Hosts MSAL.js may trust: the tenant's sign-in host and the host of its issuer.

        An External ID tenant signs in on <subdomain>.ciamlogin.com, but the issuer in its metadata is on
        <tenant ID>.ciamlogin.com. MSAL checks the issuer and, without that second host, stops every sign-in with
        "endpoints_resolution_error".
        """
        return [f"{self.entra_tenant_subdomain}.ciamlogin.com", f"{self.entra_tenant_id}.ciamlogin.com"]

    @property
    def entra_jwks_uri(self) -> str:
        return f"https://{self.entra_tenant_subdomain}.ciamlogin.com/{self.entra_tenant_id}/discovery/v2.0/keys"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def export_process_environment(settings: Settings) -> None:
    """Put the settings that the shared classes read from os.environ into the environment.

    classes/weather_services.py reads KEY_VAULT_URL at import time and classes/google_services.py reads
    GOOGLE_API_KEY on every call; pydantic-settings reads backend/.env without exporting it.
    """
    if settings.key_vault_url:
        os.environ.setdefault("KEY_VAULT_URL", settings.key_vault_url)
    if settings.google_api_key:
        os.environ.setdefault("GOOGLE_API_KEY", settings.google_api_key.get_secret_value())


def load_app_config(path: Path) -> dict[str, Any]:
    """Read config.yaml and check that the sections the back end needs are there."""
    try:
        with open(path, "r", encoding="utf-8") as file:
            config = yaml.safe_load(file) or {}
    except FileNotFoundError as error:
        raise RuntimeError(f"config.yaml not found at {path} (CONFIG_PATH)") from error
    missing = [name for name in REQUIRED_CONFIG_SECTIONS if name not in config]
    if missing:
        raise RuntimeError(f"config.yaml has no section(s): {', '.join(missing)}")
    return config
