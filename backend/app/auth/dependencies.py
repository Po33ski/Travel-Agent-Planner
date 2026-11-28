"""FastAPI dependencies of the sign-in: the current user and role checks."""

import logging
import re
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.models import ROLE_TRAVELER, AuthenticatedUser
from app.auth.provider import AuthProvider
from app.core.errors import AuthenticationError, ErrorCode, PermissionDeniedError

logger = logging.getLogger(__name__)

bearer_scheme = HTTPBearer(
    auto_error=False,
    description="Access token for api://<API client ID>/access_as_user from Microsoft Entra External ID.",
)

DEV_USER_HEADER = "X-Dev-User"
DEV_ROLES_HEADER = "X-Dev-Roles"
_DEV_NAME = re.compile(r"^[A-Za-z0-9._-]{1,40}$")


def get_auth_provider(request: Request) -> AuthProvider:
    return request.app.state.auth_provider


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    auth_provider: Annotated[AuthProvider, Depends(get_auth_provider)],
) -> AuthenticatedUser:
    if auth_provider.settings.auth_dev_bypass:
        return _dev_user(request)
    if credentials is None or not credentials.credentials:
        raise AuthenticationError(code=ErrorCode.AUTH_REQUIRED)
    validator = await auth_provider.get_validator()
    return await validator.validate(credentials.credentials)


def _dev_user(request: Request) -> AuthenticatedUser:
    """Local development only (AUTH_DEV_BYPASS, APP_ENV=development): the user named in X-Dev-User.

    Its memory goes to the real Cosmos DB containers under the partition key "dev-<name>".
    """
    name = request.headers.get(DEV_USER_HEADER, "developer")
    if not _DEV_NAME.match(name):
        raise AuthenticationError(f"{DEV_USER_HEADER} must be 1-40 letters, digits, '.', '_' or '-'.")
    roles = tuple(
        role.strip() for role in request.headers.get(DEV_ROLES_HEADER, ROLE_TRAVELER).split(",") if role.strip()
    )
    return AuthenticatedUser(
        user_id=f"dev-{name}",
        tenant_id="dev",
        name=name,
        username=f"{name}@dev.local",
        roles=roles,
        scopes=("access_as_user",),
        is_dev_user=True,
    )


CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]


def require_roles(*roles: str):
    """Dependency for endpoints limited to app roles, e.g. Depends(require_roles(ROLE_MANAGER))."""

    async def check(user: CurrentUser) -> AuthenticatedUser:
        if not any(user.has_role(role) for role in roles):
            raise PermissionDeniedError()
        return user

    return check
