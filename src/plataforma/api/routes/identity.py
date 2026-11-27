from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from plataforma.api.deps import Context, CurrentUser
from plataforma.identity import User

router = APIRouter(tags=["identidade"])


class OidcInfo(BaseModel):
    issuer: str
    audience: str


class AuthConfig(BaseModel):
    """O que o navegador precisa para entrar. `dev`: tela de login dev, header X-Dev-User."""

    mode: Literal["oidc", "dev"]
    oidc: OidcInfo | None


@router.get("/auth/config")
def auth_config(ctx: Context) -> AuthConfig:
    oidc = ctx.settings.oidc
    info = OidcInfo(issuer=oidc.issuer, audience=oidc.audience) if oidc else None
    return AuthConfig(mode=ctx.settings.auth_mode, oidc=info)


@router.get("/me")
def me(user: CurrentUser) -> User:
    return user
