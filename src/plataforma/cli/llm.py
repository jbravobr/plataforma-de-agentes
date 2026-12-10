import os
from typing import NamedTuple

import anthropic
import typer

from plataforma.builder.assistant import build_assistant
from plataforma.cli.common import EXIT_ERROR, boundary
from plataforma.config import Effort, PlatformConfig, load_platform_config
from plataforma.evaluation.llm import build_llm_evaluator
from plataforma.generators.catalog import build_generator
from plataforma.modelo.gateway import (
    GatewayAnthropic,
    build_provedor,
    connection_log_fields,
    origin,
)
from plataforma.modelo.provedor import TEXTO, Pergunta
from plataforma.proposals.llm import build_llm_proposer
from plataforma.runtime import Env, agent_registry

llm_app = typer.Typer(no_args_is_help=True, help="LLM: o gateway e o modelo do .env.")
SYSTEM = "Responda somente com um objeto JSON."
PROMPT = 'Responda {"ok": true}.'
NOT_THE_API = (AttributeError, TypeError, ValueError)


class ModelUse(NamedTuple):
    model: str
    effort: Effort | None
    alias: str

    def __str__(self) -> str:
        return f"{self.model} (esforço {self.effort or 'nenhum'})"


def model_uses(config: PlatformConfig, env: Env) -> list[ModelUse]:
    agents = list(agent_registry(config))
    callers = [
        *(build_llm_evaluator(config, env, agent) for agent in agents),
        *(build_generator(config, False, env, agent) for agent in agents if agent.generator),
        build_llm_proposer(config, env),
    ]
    if config.builder is not None:
        callers.append(build_assistant(config, False, env))
    uses: dict[tuple[str, Effort | None], ModelUse] = {}
    for question in (caller.question for caller in callers):
        uses.setdefault(
            (question.model, question.effort),
            ModelUse(question.model, question.effort, question.alias),
        )
    return list(uses.values())


def unreachable(exc: anthropic.APIConnectionError) -> str:
    fields = connection_log_fields(exc)
    return f"sem conexão com {fields['target']} ({fields['cause']}); confira LLM_BASE_URL e a rede"


def failure(provedor: GatewayAnthropic, use: ModelUse) -> str | None:
    client = provedor.client
    question = Pergunta(provedor, system=SYSTEM, alias=use.alias, effort=use.effort)
    try:
        question.ask(PROMPT, TEXTO)
    except anthropic.APIConnectionError as exc:
        return unreachable(exc)
    except anthropic.BadRequestError as exc:
        if use.effort and failure(provedor, use._replace(effort=None)) is None:
            return (
                "o gateway recusa output_config.effort para esse modelo; troque LLM_MODEL ou "
                "libere o parâmetro no gateway"
            )
        detail = str(exc.api_message or exc.message).replace(client.api_key, "***")
        return f"pedido recusado (400); confira LLM_MODEL. Mensagem do gateway: {detail}"
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
        return f"acesso negado ({exc.status_code}); confira LLM_API_KEY e a permissão da chave"
    except anthropic.NotFoundError:
        return (
            "não encontrado (404); confira LLM_MODEL e LLM_BASE_URL, que não pode terminar em /v1"
        )
    except anthropic.APIStatusError as exc:
        return f"o gateway respondeu {exc.status_code}"
    except NOT_THE_API:
        return "a resposta não é da API da Anthropic; confira LLM_BASE_URL"
    return None


def warn_unlisted(client: anthropic.Anthropic, models: list[str]) -> None:
    try:
        available = [model.id for model in client.models.list()]
    except (anthropic.APIStatusError, *NOT_THE_API) as exc:
        reason = getattr(exc, "status_code", "resposta fora do formato")
        typer.echo(f"aviso: o gateway não listou os modelos ({reason})", err=True)
        return
    for model in models:
        if model not in available:
            typer.echo(
                f"aviso: {model} não está entre os modelos do gateway "
                f"({', '.join(available) or 'nenhum'}); defina LLM_MODEL com um deles no .env",
                err=True,
            )


@llm_app.command("check")
def check() -> None:
    """Confere o LLM do .env: imprime o destino e os modelos, avisa modelo que o gateway não
    lista e faz uma chamada curta por modelo e esforço, igual à do worker. Sai com 2 se alguma
    falha."""
    with boundary():
        config = load_platform_config()
        uses = model_uses(config, os.environ)
        provedor = build_provedor(config, os.environ)
    client = provedor.client
    typer.echo(f"destino: {origin(client.base_url)}")
    for use in uses:
        typer.echo(f"modelo: {use}")
    try:
        warn_unlisted(client, list(dict.fromkeys(use.model for use in uses)))
    except anthropic.APIConnectionError as exc:
        typer.echo(f"erro: {unreachable(exc)}", err=True)
        raise typer.Exit(EXIT_ERROR) from exc
    failed = False
    for use in uses:
        problem = failure(provedor, use)
        if problem is None:
            typer.echo(f"{use}: ok")
        else:
            typer.echo(f"erro: {use}: {problem}", err=True)
            failed = True
    if failed:
        raise typer.Exit(EXIT_ERROR)
