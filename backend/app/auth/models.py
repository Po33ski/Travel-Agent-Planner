"""The signed-in user, taken only from a validated access token (never from the request body)."""

from pydantic import BaseModel, ConfigDict

# App roles defined on the API app registration (azure_app_config.md, section 10)
ROLE_MANAGER = "Manager"
ROLE_TRAVELER = "Traveler"


class AuthenticatedUser(BaseModel):
    model_config = ConfigDict(frozen=True)

    # oid: the same in every app of the external tenant, so the memory of the console chat carries over.
    # It is the partition key of the user's items in Cosmos DB.
    user_id: str
    tenant_id: str
    # For the greeting only: names and e-mail addresses can change and are not unique
    name: str | None = None
    username: str | None = None
    roles: tuple[str, ...] = ()
    scopes: tuple[str, ...] = ()
    is_dev_user: bool = False

    def has_role(self, role: str) -> bool:
        return role in self.roles

    @property
    def primary_role(self) -> str | None:
        """The role stored in the profile (userRole), as USER_ROLE of the console chat."""
        if self.has_role(ROLE_MANAGER):
            return ROLE_MANAGER
        if self.has_role(ROLE_TRAVELER):
            return ROLE_TRAVELER
        return None

    def to_signed_in_user(self):
        """The SignedInUser of the console chat, which UserMemoryStore.sign_in() expects."""
        from classes.user_sign_in_services import SignedInUser

        return SignedInUser(user_id=self.user_id, tenant_id=self.tenant_id, name=self.name, username=self.username)
