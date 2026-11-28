"""Sign-in and registration.

Sign-up and sign-in happen on the hosted pages of Microsoft Entra External ID (user flow
travel-planner-last-flow): the front end starts them with MSAL.js (loginRedirect; prompt="create" opens the
sign-up page directly). The back end never sees a password. After every sign-in the front end calls
POST /auth/session: the first call creates the user's profile in Cosmos DB (the registration on the back end),
later calls record the visit, which keeps the profile's TTL running.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import MemoryDep, SettingsDep
from app.auth.dependencies import CurrentUser, get_auth_provider
from app.auth.provider import AuthProvider
from app.schemas.auth import AuthConfigResponse, SessionResponse, UserInfo
from app.schemas.errors import COMMON_ERROR_RESPONSES

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_info(user) -> UserInfo:
    return UserInfo(user_id=user.user_id, name=user.name, username=user.username, roles=list(user.roles))


@router.get("/config", response_model=AuthConfigResponse, summary="MSAL configuration for the front end (public)")
async def auth_config(
    settings: SettingsDep, auth_provider: Annotated[AuthProvider, Depends(get_auth_provider)]
) -> AuthConfigResponse:
    api_client_id, spa_client_id = await auth_provider.client_ids()
    return AuthConfigResponse(
        enabled=bool(api_client_id and spa_client_id) and not settings.auth_dev_bypass,
        dev_bypass=settings.auth_dev_bypass,
        authority=settings.entra_authority,
        tenant_id=settings.entra_tenant_id,
        known_authorities=[f"{settings.entra_tenant_subdomain}.ciamlogin.com"],
        spa_client_id=spa_client_id,
        api_scopes=[f"api://{api_client_id}/{settings.entra_api_scope}"] if api_client_id else [],
    )


@router.get("/me", response_model=UserInfo, responses=COMMON_ERROR_RESPONSES, summary="The signed-in user")
async def me(user: CurrentUser) -> UserInfo:
    return _user_info(user)


@router.post(
    "/session",
    response_model=SessionResponse,
    responses=COMMON_ERROR_RESPONSES,
    summary="Register or sign in: create or update the user's profile",
)
async def start_session(user: CurrentUser, memory: MemoryDep) -> SessionResponse:
    profile, is_new = await memory.register(user)
    return SessionResponse(user=_user_info(user), is_new_user=is_new, profile_created_at=profile.get("created_at"))
