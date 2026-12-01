"""Token validation (Entra External ID access tokens) and the sign-in endpoints."""

import asyncio
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.provider import AuthProvider
from app.auth.token_validator import EntraTokenValidator
from app.core.errors import AuthenticationError, ErrorCode, PermissionDeniedError
from app.core.settings import Settings
from tests.conftest import make_settings

TENANT = "488675e0-3165-4a5e-b342-a3b2d327581b"
API_CLIENT_ID = "11111111-2222-3333-4444-555555555555"
ISSUER = f"https://{TENANT}.ciamlogin.com/{TENANT}/v2.0"

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def make_validator() -> EntraTokenValidator:
    return EntraTokenValidator(
        tenant_id=TENANT,
        issuer=ISSUER,
        jwks_uri="https://unused.example.com/keys",
        api_client_id=API_CLIENT_ID,
        required_scope="access_as_user",
        key_resolver=lambda token: PRIVATE_KEY.public_key(),
    )


def make_token(key=PRIVATE_KEY, **overrides) -> str:
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": API_CLIENT_ID,
        "sub": "subject",
        "oid": "oid-123",
        "tid": TENANT,
        "iat": now,
        "nbf": now,
        "exp": now + 600,
        "scp": "access_as_user",
        "name": "Ola",
        "emails": ["ola@example.com"],
        "roles": ["Traveler"],
        **overrides,
    }
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test-key"})


def validate(token: str):
    return asyncio.run(make_validator().validate(token))


def test_valid_token_gives_the_user():
    user = validate(make_token())
    assert user.user_id == "oid-123"
    assert user.username == "ola@example.com"
    assert user.roles == ("Traveler",)
    assert user.primary_role == "Traveler"


def test_app_id_uri_audience_is_accepted():
    assert validate(make_token(aud=f"api://{API_CLIENT_ID}")).user_id == "oid-123"


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"exp": int(time.time()) - 3600, "iat": int(time.time()) - 7200, "nbf": int(time.time()) - 7200},
         ErrorCode.AUTH_TOKEN_EXPIRED),
        ({"aud": "someone-else"}, ErrorCode.AUTH_INVALID_TOKEN),
        ({"iss": "https://login.microsoftonline.com/other/v2.0"}, ErrorCode.AUTH_INVALID_TOKEN),
        ({"tid": "other-tenant"}, ErrorCode.AUTH_INVALID_TOKEN),
        ({"oid": None}, ErrorCode.AUTH_INVALID_TOKEN),
    ],
)
def test_invalid_tokens_are_rejected(overrides, code):
    with pytest.raises(AuthenticationError) as error:
        validate(make_token(**overrides))
    assert error.value.code == code
    assert error.value.status_code == 401
    assert "Bearer" in error.value.headers["WWW-Authenticate"]


def test_wrong_signature_is_rejected():
    with pytest.raises(AuthenticationError):
        validate(make_token(key=OTHER_KEY))


def test_hs256_token_is_rejected():
    token = jwt.encode({"oid": "x"}, "a-shared-secret-that-is-long-enough-1234", algorithm="HS256")
    with pytest.raises(AuthenticationError):
        validate(token)


def test_garbage_token_is_rejected():
    with pytest.raises(AuthenticationError) as error:
        validate("not-a-jwt")
    assert error.value.code == ErrorCode.AUTH_INVALID_TOKEN


def test_token_without_the_api_scope_is_forbidden():
    with pytest.raises(PermissionDeniedError) as error:
        validate(make_token(scp="User.Read"))
    assert error.value.code == ErrorCode.AUTH_INSUFFICIENT_SCOPE


def test_endpoints_with_a_real_token(app):
    app.dependency_overrides.pop(get_current_user)
    app.state.auth_provider = AuthProvider(app.state.settings, app.state.registry, validator=make_validator())
    with TestClient(app) as client:
        assert client.get("/api/v1/auth/me").json()["error"]["code"] == "AUTH_REQUIRED"
        headers = {"Authorization": f"Bearer {make_token()}"}
        me = client.get("/api/v1/auth/me", headers=headers)
        assert me.status_code == 200
        assert me.json() == {"user_id": "oid-123", "name": "Ola", "username": "ola@example.com", "roles": ["Traveler"]}

        first = client.post("/api/v1/auth/session", headers=headers).json()
        second = client.post("/api/v1/auth/session", headers=headers).json()
        assert first["is_new_user"] is True and second["is_new_user"] is False
        assert first["profile_created_at"]

        bad = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {make_token(aud='x')}"})
        assert bad.status_code == 401
        assert bad.headers["WWW-Authenticate"].startswith("Bearer")


def test_without_api_registration_auth_is_not_configured(app):
    app.dependency_overrides.pop(get_current_user)
    with TestClient(app) as client:
        response = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer abc"})
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "AUTH_NOT_CONFIGURED"
        config = client.get("/api/v1/auth/config").json()
        assert config["enabled"] is False
        assert config["authority"] == "https://travelplannercustomers.ciamlogin.com/"


def test_auth_config_with_client_ids(services):
    from app.main import create_app
    from app.services.registry import ServiceRegistry

    registry = ServiceRegistry(None)
    registry.set_services(services)
    settings = make_settings(entra_api_client_id=API_CLIENT_ID, entra_spa_client_id="spa-id")
    with TestClient(create_app(settings, registry=registry, config=services.config)) as client:
        config = client.get("/api/v1/auth/config").json()
    assert config["enabled"] is True
    assert config["spa_client_id"] == "spa-id"
    assert config["api_scopes"] == [f"api://{API_CLIENT_ID}/access_as_user"]
    # MSAL.js accepts the tenant's metadata only when the host of its issuer is listed as well
    assert config["known_authorities"] == [
        "travelplannercustomers.ciamlogin.com",
        "488675e0-3165-4a5e-b342-a3b2d327581b.ciamlogin.com",
    ]


def test_dev_bypass_only_in_development():
    with pytest.raises(ValueError):
        Settings(_env_file=None, app_env="production", key_vault_url="https://kv", auth_dev_bypass=True)
    settings = Settings(_env_file=None, app_env="development", key_vault_url="https://kv", auth_dev_bypass=True)
    assert settings.auth_dev_bypass


def test_dev_bypass_user(services):
    from app.main import create_app
    from app.services.registry import ServiceRegistry

    registry = ServiceRegistry(None)
    registry.set_services(services)
    settings = Settings(_env_file=None, app_env="development", key_vault_url="https://kv", auth_dev_bypass=True)
    with TestClient(create_app(settings, registry=registry, config=services.config)) as client:
        me = client.get("/api/v1/auth/me", headers={"X-Dev-User": "tester", "X-Dev-Roles": "Manager"}).json()
        assert me["user_id"] == "dev-tester" and me["roles"] == ["Manager"]
        assert client.get("/api/v1/auth/me", headers={"X-Dev-User": "bad name!"}).status_code == 401
