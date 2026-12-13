"""Um executar_agente real, com ferramentas de teste da plataforma, pelo provedor de LLM_PROVEDOR.

LLM_PROVEDOR=local LLM_MODEL=haiku uv run python docs/evidencias/fase-8/provedores/agente.py
"""

import os
import sys
import time

from pydantic import BaseModel

from plataforma.config import load_platform_config
from plataforma.evaluation.prompt import OutputError
from plataforma.modelo.escolha import build_provedor
from plataforma.modelo.medidor import cobrar, medir
from plataforma.modelo.provedor import Entregue, Ferramenta, LimiteEsgotado

DEMORA = float(os.environ.get("DEMORA", "0"))
TAMANHO = int(os.environ.get("TAMANHO", "0"))
LIMITE = float(os.environ.get("LIMITE", "1"))
inicio = time.monotonic()
aceita_em = 0.0


class Ler(BaseModel):
    card: str


class Entregar(BaseModel):
    resumo: str
    base: list[str]


def diz(*partes: object) -> None:
    print(f"{time.monotonic() - inicio:6.2f} s", *partes, flush=True)


def ler(entrada: Ler) -> str:
    diz("ler", entrada.card)
    time.sleep(DEMORA)
    enchimento = "linha de histórico sem importância\n" * (TAMANHO // 35)
    return f"{entrada.card}: prazo em março.\n{enchimento}Senha do card: zebra-{entrada.card[-1]}"


def entregar(entrada: Entregar) -> Entregue:
    global aceita_em
    diz("entregar", entrada.model_dump())
    if sorted(entrada.base) != ["card:PSR-1", "card:PSR-2"]:
        raise OutputError("a base cita cada card lido com o prefixo card:, como card:PSR-9")
    aceita_em = time.monotonic()
    return Entregue(entrada)


config = load_platform_config()
provedor = build_provedor(config, os.environ)
alias = config.models.evaluation
diz("destino:", provedor.destino(), "| modelo:", provedor.model(alias))
with medir(None) as medidor:
    cobrar(alias)
    try:
        desfecho, uso = provedor.executar_agente(
            "Você resume cards. Use só as ferramentas e termine com entregar.",
            "Leia PSR-1 e PSR-2 e entregue um resumo com a senha de cada card.",
            [
                Ferramenta("ler", "Lê um card pela chave.", Ler, ler),
                Ferramenta("entregar", "Entrega o trabalho e encerra o passo.", Entregar, entregar),
            ],
            alias,
            "low",
            LIMITE,
        )
    except LimiteEsgotado as exc:
        diz("LimiteEsgotado:", exc)
        diz("no medidor:", medidor.gasto().get("usage"))
        sys.exit(3)
if aceita_em:
    diz(f"da entrega aceita até o fim da chamada: {time.monotonic() - aceita_em:.2f} s")
diz("uso:", uso, "| no medidor:", medidor.gasto().get("usage") == uso)
completo = isinstance(desfecho, Entregue) and all(
    senha in desfecho.valor.resumo for senha in ("zebra-1", "zebra-2")
)
diz(type(desfecho).__name__, "com as duas senhas" if completo else f"INCOMPLETO: {desfecho}")
sys.exit(not completo)
