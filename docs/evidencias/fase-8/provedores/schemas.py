"""Uma chamada real por schema de consumidor, pelo provedor de LLM_PROVEDOR.

LLM_PROVEDOR=local LLM_MODEL=haiku uv run python docs/evidencias/fase-8/provedores/schemas.py
"""

import os
import sys
import time

from plataforma.builder.assistant import BuilderReply
from plataforma.config import load_platform_config
from plataforma.evaluation.prompt import ModelOutput
from plataforma.generators.adr import AdrDraft
from plataforma.generators.diagrams import DIAGRAM_TYPES
from plataforma.generators.dr import DrDraft
from plataforma.modelo.escolha import build_provedor
from plataforma.modelo.provedor import ErroDoProvedor, formato_json
from plataforma.proposals.prompt import ProposalOutput

SCHEMAS = [ModelOutput, ProposalOutput, AdrDraft, DrDraft, BuilderReply, *DIAGRAM_TYPES.values()]
SISTEMA = "Você preenche exemplos fictícios e curtos no formato pedido, em português."
MENSAGEM = "Preencha um exemplo mínimo e válido sobre um serviço de pagamentos fictício."

config = load_platform_config()
provedor = build_provedor(config, os.environ)
print("destino:", provedor.destino())
falhas = 0
for shape in SCHEMAS:
    inicio = time.monotonic()
    try:
        resposta, uso = provedor.responder_json(
            SISTEMA, MENSAGEM, formato_json(shape), config.models.evaluation, "low"
        )
    except ErroDoProvedor as exc:
        falhas += 1
        print(f"{shape.__name__}: ERRO {exc}", flush=True)
        continue
    tempo = time.monotonic() - inicio
    ok = isinstance(resposta, shape)
    falhas += not ok
    detalhe = "" if ok else f" {str(resposta)[:300]}"
    print(
        f"{shape.__name__}: {type(resposta).__name__}{detalhe}, {tempo:.1f} s, "
        f"{uso.cost_usd:.4f} USD, {uso.output_tokens} tokens de saída",
        flush=True,
    )
sys.exit(bool(falhas))
