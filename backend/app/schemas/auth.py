"""Sign-in endpoints: the MSAL configuration for the front end and the signed-in user."""

from datetime import datetime

from pydantic import BaseModel, Field


class AuthConfigResponse(BaseModel):
    """What MSAL.js needs. Public: client IDs and the tenant are not secrets."""

    enabled: bool = Field(description="False until the app registrations exist (or with the dev bypass).")
    dev_bypass: bool
    authority: str
    tenant_id: str
    known_authorities: list[str]
    spa_client_id: str | None
    api_scopes: list[str] = Field(description="Scopes to request for the API access token.")


class UserInfo(BaseModel):
    user_id: str
    name: str | None
    username: str | None
    roles: list[str]


class SessionResponse(BaseModel):
    user: UserInfo
    # True on the first sign-in: the profile was just created (the "registration" on the back end)
    is_new_user: bool
    profile_created_at: datetime | None
