from collections.abc import Callable, Mapping
from pathlib import Path
from typing import NamedTuple

from plataforma.config import ConfigError, PlatformConfig
from plataforma.modelo.gateway import GatewayAnthropic, anthropic_client, url_without_credential
from plataforma.modelo.gateway_openai import GatewayOpenAI, openai_client
from plataforma.modelo.headless import Headless
from plataforma.modelo.ponte_claude import achar_claude, raiz_padrao
from plataforma.modelo.provedor import ProvedorConfigurado
from plataforma.modelo.servidor_mcp import SO_O_HOST, Escuta
from plataforma.modelo.transporte_local import TransporteLocal
from plataforma.modelo.transporte_ponte import TransportePonte, ponte_client

Env = Mapping[str, str]


def _anthropic(config: PlatformConfig, env: Env) -> ProvedorConfigurado:
    return GatewayAnthropic(
        anthropic_client(env), config.models, env, max_tokens=config.models.max_tokens
    )


def _openai(config: PlatformConfig, env: Env) -> ProvedorConfigurado:
    return GatewayOpenAI(
        openai_client(env), config.models, env, max_tokens=config.models.max_tokens
    )


def _local(config: PlatformConfig, env: Env) -> ProvedorConfigurado:
    try:
        claude = achar_claude(env.get("LLM_CLAUDE", "").strip() or "claude")
    except ValueError as exc:
        raise ConfigError(f"{exc}; confira LLM_CLAUDE") from exc
    raiz = env.get("LLM_RAIZ", "").strip()
    transporte = TransporteLocal([claude], Path(raiz) if raiz else raiz_padrao())
    return Headless(transporte, config.models.headless, env)


def _escuta(env: Env) -> Escuta:
    """Num contêiner, o servidor MCP do passo fica numa porta fixa, que o compose publica no
    127.0.0.1 do host. Fora dele, o padrão serve."""
    porta = env.get("LLM_MCP_PORTA", "").strip() or str(SO_O_HOST.porta)
    if not (porta.isascii() and porta.isdecimal() and int(porta) <= 65535):
        raise ConfigError("LLM_MCP_PORTA precisa ser uma porta de 0 a 65535")
    return Escuta(env.get("LLM_MCP_ENDERECO", "").strip() or SO_O_HOST.endereco, int(porta))


def _ponte(config: PlatformConfig, env: Env) -> ProvedorConfigurado:
    url = url_without_credential(env, "LLM_PONTE_URL")
    token = env.get("LLM_PONTE_TOKEN", "").strip()
    if not url or not token:
        raise ConfigError("o provedor ponte precisa de LLM_PONTE_URL e de LLM_PONTE_TOKEN")
    if not (token.isascii() and token.isprintable()):
        raise ConfigError("LLM_PONTE_TOKEN tem caractere fora do ASCII imprimível")
    transporte = TransportePonte(ponte_client(url, token))
    return Headless(transporte, config.models.headless, env, _escuta(env))


class Opcao(NamedTuple):
    montar: Callable[[PlatformConfig, Env], ProvedorConfigurado]
    exige: tuple[str, ...]


OPCOES = {
    "anthropic": Opcao(_anthropic, ("LLM_API_KEY",)),
    "openai": Opcao(_openai, ("LLM_BASE_URL", "LLM_API_KEY")),
    "local": Opcao(_local, ()),
    "ponte": Opcao(_ponte, ("LLM_PONTE_URL", "LLM_PONTE_TOKEN")),
}


def _opcao(env: Env) -> Opcao | None:
    return OPCOES.get(env.get("LLM_PROVEDOR", "").strip() or "anthropic")


def provedor_configurado(env: Env) -> bool:
    opcao = _opcao(env)
    return opcao is not None and all(env.get(nome, "").strip() for nome in opcao.exige)


def build_provedor(config: PlatformConfig, env: Env) -> ProvedorConfigurado:
    opcao = _opcao(env)
    if opcao is None:
        raise ConfigError(f"LLM_PROVEDOR precisa ser um destes: {', '.join(OPCOES)}")
    return opcao.montar(config, env)
