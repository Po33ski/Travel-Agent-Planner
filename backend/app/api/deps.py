"""Shared FastAPI dependencies. The objects live on app.state (created in app/main.py), so tests can swap them."""

from typing import Annotated

from fastapi import Depends, Request

from app.core.settings import Settings
from app.services.conversation_manager import ConversationManager
from app.services.dictation import DictationService
from app.services.memory_service import MemoryService
from app.services.proposals import ProposalStore
from app.services.registry import AzureServices, ServiceRegistry


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_registry(request: Request) -> ServiceRegistry:
    return request.app.state.registry


def get_conversation_manager(request: Request) -> ConversationManager:
    return request.app.state.conversations


def get_proposal_store(request: Request) -> ProposalStore:
    return request.app.state.proposals


def get_dictation(request: Request) -> DictationService:
    return request.app.state.dictation


async def get_services(registry: Annotated[ServiceRegistry, Depends(get_registry)]) -> AzureServices:
    return await registry.get()


async def get_memory_service(services: Annotated[AzureServices, Depends(get_services)]) -> MemoryService:
    return MemoryService(services.memory_store)


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
RegistryDep = Annotated[ServiceRegistry, Depends(get_registry)]
ServicesDep = Annotated[AzureServices, Depends(get_services)]
ConversationsDep = Annotated[ConversationManager, Depends(get_conversation_manager)]
ProposalsDep = Annotated[ProposalStore, Depends(get_proposal_store)]
DictationDep = Annotated[DictationService, Depends(get_dictation)]
MemoryDep = Annotated[MemoryService, Depends(get_memory_service)]
