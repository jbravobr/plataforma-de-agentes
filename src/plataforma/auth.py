from collections.abc import Callable, Mapping
from typing import Any

import jwt
from pydantic import ValidationError

from plataforma.identity import Principal
from plataforma.settings import OidcSettings

ALGORITHMS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512"]
DEV_USER_HEADER = "X-Dev-User"

KeyResolver = Callable[[str], Any]


class AuthError(Exception):
    """Credencial ausente ou inválida: 401."""


class AuthUnavailableError(Exception):
    """O provedor de identidade não respondeu (JWKS): 503."""


def _principal(subject: Any, display_name: Any, email: Any) -> Principal:
    try:
        return Principal(subject=subject, display_name=display_name, email=email)
    except ValidationError as exc:
        raise AuthError(f"identidade inválida: {exc.errors()[0]['msg']}") from exc


def principal_from_claims(claims: Mapping[str, Any]) -> Principal:
    subject = claims["sub"]
    name = claims.get("name") or claims.get("preferred_username") or claims.get("email")
    return _principal(subject, name or subject, claims.get("email"))


class OidcVerifier:
    """Valida o JWT do provedor OIDC: assinatura (JWKS), iss, aud e exp."""

    def __init__(self, issuer: str, audience: str, resolve_key: KeyResolver):
        self._issuer = issuer
        self._audience = audience
        self._resolve_key = resolve_key

    @classmethod
    def from_settings(cls, oidc: OidcSettings) -> "OidcVerifier":
        client = jwt.PyJWKClient(oidc.jwks_url, cache_keys=True, timeout=10)
        return cls(oidc.issuer, oidc.audience, lambda token: client.get_signing_key_from_jwt(token))

    def verify(self, token: str) -> Principal:
        try:
            claims = jwt.decode(
                token,
                self._resolve_key(token),
                algorithms=ALGORITHMS,
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except jwt.PyJWKClientConnectionError as exc:
            raise AuthUnavailableError("provedor de identidade indisponível") from exc
        except jwt.PyJWTError as exc:
            raise AuthError(f"token inválido: {exc}") from exc
        return principal_from_claims(claims)


def bearer_token(authorization: str | None) -> str:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthError("envie Authorization: Bearer <token>")
    return token.strip()


def dev_principal(header: str | None) -> Principal:
    """Modo dev (só PLATAFORMA_ENV=local): o header diz quem é a pessoa."""
    if not header or not header.strip():
        raise AuthError(f"modo dev: envie o header {DEV_USER_HEADER} com o seu usuário")
    subject = header.strip()
    return _principal(subject, subject, None)
