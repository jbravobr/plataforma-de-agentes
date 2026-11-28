import base64
import hmac
import json
import time
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from workers import OAUTH

from plataforma.api.app import create_app
from plataforma.auth import OidcVerifier
from plataforma.identity import UserRow
from plataforma.settings import OidcSettings, Settings

pytestmark = pytest.mark.postgres

ISSUER = "https://idp.example/"
AUDIENCE = "plataforma-api"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwks() -> dict:
    public = jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key(), as_dict=True)
    return {"keys": [{**public, "kid": "k1", "use": "sig", "alg": "RS256"}]}


def token(key=KEY, algorithm="RS256", **overrides) -> str:
    now = datetime.now(UTC)
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "ana-sub",
        "name": "Ana Souza",
        "email": "ana@example.com",
        "iat": now,
        "exp": now + timedelta(minutes=5),
        **overrides,
    }
    return jwt.encode(claims, key, algorithm=algorithm, headers={"kid": "k1"})


@pytest.fixture
def dev_client(db_url):
    settings = Settings(env="local", auth_mode="dev", database_url=db_url, **OAUTH)
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def oidc_client(db_url, monkeypatch):
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: jwks())
    oidc = OidcSettings(issuer=ISSUER, audience=AUDIENCE, jwks_url="https://idp.example/jwks")
    settings = Settings(oidc=oidc, database_url=db_url, jira_cloud_id="cloud-1", **OAUTH)
    with TestClient(create_app(settings, verifier=OidcVerifier.from_settings(oidc))) as client:
        yield client


def bearer(value: str) -> dict:
    return {"Authorization": f"Bearer {value}"}


@pytest.mark.xfail(strict=True, reason="o request id com quebra de linha no fim passa")
def test_a_client_request_id_counts_only_when_the_whole_value_has_the_format():
    from plataforma.api.errors import request_id_of

    assert request_id_of("req-1") == "req-1"
    assert request_id_of("req-1\n") != "req-1\n"
    assert len(request_id_of("x" * 65)) == 32


def test_dev_mode_needs_the_dev_user_header(dev_client):
    response = dev_client.get("/api/v1/me", headers={"X-Request-ID": "req-1"})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json() == {
        "code": "unauthenticated",
        "message": "modo dev: envie o header X-Dev-User com o seu usuário",
        "request_id": "req-1",
    }


def test_dev_mode_creates_the_user_on_first_access_only(dev_client, db_url):
    first = dev_client.get("/api/v1/me", headers={"X-Dev-User": "ana"}).json()
    second = dev_client.get("/api/v1/me", headers={"X-Dev-User": "ana"}).json()

    assert first == second
    assert (first["subject"], first["display_name"]) == ("ana", "ana")
    engine = create_engine(db_url)
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(UserRow)) == 1
    engine.dispose()


def test_auth_config_tells_the_browser_which_login_to_show(dev_client, oidc_client):
    assert dev_client.get("/api/v1/auth/config").json() == {"mode": "dev", "oidc": None}
    assert oidc_client.get("/api/v1/auth/config").json() == {
        "mode": "oidc",
        "oidc": {"issuer": ISSUER, "audience": AUDIENCE},
    }


def test_oidc_token_identifies_the_user_by_subject(oidc_client):
    response = oidc_client.get("/api/v1/me", headers=bearer(token()))

    assert response.status_code == 200
    body = response.json()
    assert (body["subject"], body["display_name"], body["email"]) == (
        "ana-sub",
        "Ana Souza",
        "ana@example.com",
    )


def test_oidc_updates_name_and_email_from_the_token(oidc_client):
    oidc_client.get("/api/v1/me", headers=bearer(token()))

    body = oidc_client.get("/api/v1/me", headers=bearer(token(name="Ana S.", email=None))).json()

    assert (body["display_name"], body["email"]) == ("Ana S.", None)


@pytest.mark.parametrize(
    "credentials",
    [
        pytest.param(lambda: token(exp=datetime.now(UTC) - timedelta(seconds=1)), id="expirado"),
        pytest.param(lambda: token(aud="outra-api"), id="audience"),
        pytest.param(lambda: token(iss="https://outro.example/"), id="issuer"),
        pytest.param(lambda: token(key=OTHER_KEY), id="assinatura"),
        pytest.param(lambda: token(sub=None), id="sem-sub"),
        pytest.param(lambda: "nao-e-jwt", id="lixo"),
    ],
)
def test_oidc_rejects_invalid_tokens(oidc_client, credentials):
    response = oidc_client.get("/api/v1/me", headers=bearer(credentials()))

    assert response.status_code == 401
    assert response.json()["code"] == "unauthenticated"


def test_oidc_rejects_symmetric_token_signed_with_the_public_key(oidc_client):
    def part(data: dict) -> bytes:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=")

    claims = {"iss": ISSUER, "aud": AUDIENCE, "sub": "x", "exp": time.time() + 300}
    signing_input = part({"alg": "HS256", "kid": "k1"}) + b"." + part(claims)
    secret = KEY.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    signature = base64.urlsafe_b64encode(hmac.digest(secret, signing_input, "sha256"))
    forged = (signing_input + b"." + signature.rstrip(b"=")).decode()

    assert oidc_client.get("/api/v1/me", headers=bearer(forged)).status_code == 401


def test_oidc_mode_ignores_the_dev_header(oidc_client):
    response = oidc_client.get("/api/v1/me", headers={"X-Dev-User": "ana"})

    assert response.status_code == 401
    assert response.json()["message"] == "envie Authorization: Bearer <token>"
