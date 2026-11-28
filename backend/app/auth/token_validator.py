"""Validation of access tokens issued by Microsoft Entra External ID for the Travel Planner API.

The front end signs the user in with MSAL.js (sign-up and sign-in happen on the tenant's hosted pages, user flow
travel-planner-last-flow) and sends the access token for the scope api://<api client id>/access_as_user as
"Authorization: Bearer ...". The back end checks:
- the signature (RS256, keys from the tenant's JWKS endpoint, cached and refreshed when a new key ID appears);
- the issuer (v2.0 tokens of the external tenant) and the tenant ID;
- the audience (the API app registration);
- expiry and not-before, with a small leeway;
- the delegated scope access_as_user, so a token for another API or an app-only token is not accepted.
"""

import asyncio
import logging
import ssl
from collections.abc import Callable
from typing import Any

import jwt

from app.auth.models import AuthenticatedUser
from app.core.errors import AuthenticationError, ErrorCode, PermissionDeniedError, ServiceUnavailableError

logger = logging.getLogger(__name__)

ALLOWED_ALGORITHMS = ["RS256"]
JWKS_CACHE_SECONDS = 3600
JWKS_TIMEOUT_SECONDS = 10

# Returns the public key for a token (the key with the token's "kid")
KeyResolver = Callable[[str], Any]


class EntraTokenValidator:
    def __init__(
        self,
        *,
        tenant_id: str,
        issuer: str,
        jwks_uri: str,
        api_client_id: str,
        required_scope: str,
        leeway_seconds: int = 60,
        key_resolver: KeyResolver | None = None,
    ):
        self.tenant_id = tenant_id
        self.issuer = issuer
        self.jwks_uri = jwks_uri
        # v2.0 access tokens carry the client ID; the App ID URI form is accepted too
        self.audiences = [api_client_id, f"api://{api_client_id}"]
        self.required_scope = required_scope
        self.leeway_seconds = leeway_seconds
        self._key_resolver = key_resolver or self._key_from_jwks
        self._jwks_client: jwt.PyJWKClient | None = None

    def _key_from_jwks(self, token: str) -> Any:
        """Blocking (urllib): called in a worker thread."""
        if self._jwks_client is None:
            self._jwks_client = jwt.PyJWKClient(
                self.jwks_uri,
                cache_keys=True,
                lifespan=JWKS_CACHE_SECONDS,
                timeout=JWKS_TIMEOUT_SECONDS,
                # The operating system's trust store (also trusts a local TLS-inspecting antivirus root)
                ssl_context=ssl.create_default_context(),
            )
        return self._jwks_client.get_signing_key_from_jwt(token).key

    async def validate(self, token: str) -> AuthenticatedUser:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError:
            raise AuthenticationError("The access token is malformed.", code=ErrorCode.AUTH_INVALID_TOKEN)
        if header.get("alg") not in ALLOWED_ALGORITHMS:
            raise AuthenticationError("The access token is not valid.", code=ErrorCode.AUTH_INVALID_TOKEN)

        try:
            key = await asyncio.to_thread(self._key_resolver, token)
        except jwt.PyJWKClientConnectionError as error:
            logger.error("The signing keys of Entra External ID are not reachable: %s", error)
            raise ServiceUnavailableError(
                "The sign-in service is not reachable right now.", code=ErrorCode.AUTH_PROVIDER_UNAVAILABLE
            )
        except jwt.PyJWKClientError:
            # Unknown key ID: a token of another tenant or a forged one
            raise AuthenticationError("The access token is not valid.", code=ErrorCode.AUTH_INVALID_TOKEN)

        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=ALLOWED_ALGORITHMS,
                audience=self.audiences,
                issuer=self.issuer,
                leeway=self.leeway_seconds,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.ExpiredSignatureError:
            raise AuthenticationError("Your session has expired. Please sign in again.", code=ErrorCode.AUTH_TOKEN_EXPIRED)
        except jwt.InvalidTokenError as error:
            logger.info("Rejected access token: %s", error)
            raise AuthenticationError("The access token is not valid.", code=ErrorCode.AUTH_INVALID_TOKEN)

        return self._user_from_claims(claims)

    def _user_from_claims(self, claims: dict[str, Any]) -> AuthenticatedUser:
        if claims.get("tid") != self.tenant_id or not isinstance(claims.get("oid"), str) or not claims["oid"]:
            raise AuthenticationError("The access token is not valid.", code=ErrorCode.AUTH_INVALID_TOKEN)

        scopes = tuple(str(claims.get("scp", "")).split())
        if self.required_scope not in scopes:
            raise PermissionDeniedError(
                "The access token does not grant access to the Travel Planner API.",
                code=ErrorCode.AUTH_INSUFFICIENT_SCOPE,
            )

        roles = claims.get("roles") or []
        emails = claims.get("emails") or []
        username = claims.get("preferred_username") or claims.get("email") or (emails[0] if emails else None)
        return AuthenticatedUser(
            user_id=claims["oid"],
            tenant_id=claims["tid"],
            name=claims.get("name"),
            username=username,
            roles=tuple(role for role in roles if isinstance(role, str)),
            scopes=scopes,
        )
