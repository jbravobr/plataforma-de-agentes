"""Mede, com o Claude Code logado nesta máquina, se a fase retomada repete anotações antigas.

Uso, na raiz do repositório:  uv run python scripts/medir_retomada.py --rodadas 5 --saida resultado.json
Usa um banco temporário e um card inventado; não lê nem muda os dados da plataforma."""

import argparse
import json
import secrets
import tempfile
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from plataforma import agente as agentes
from plataforma import execucoes as ex
from plataforma.artefatos import Artefatos
from plataforma.banco import abrir
from plataforma.cadastros import Agente, Cadastro, Workflow
from plataforma.conexoes import NIVEIS_DO_CLAUDE, ProvedorHeadless, TransportePonte, ponte_client
from plataforma.configuracoes import Headless
from plataforma.modelo.ponte_claude import Ponte, ServidorDaPonte, achar_claude, raiz_padrao
from plataforma.modelo.provedor import Ferramenta
from plataforma.modelo.servidor_mcp import Escuta
from plataforma.modelo.tipos import OutputError

PORTA_MCP = 8799
ACESSO = Headless(modo="headless", url_da_ponte="http://127.0.0.1:8765", token="t" * 43)
AGORA = datetime.now(UTC)
CARD = """Conciliação de pagamentos fora da janela noturna
O lote de conciliação passa da janela (0h às 5h) no fim do mês, com pico de 1,2 milhão de
lançamentos. Queremos processar em fila, durante o dia, sem parar o lote atual.
Os lançamentos chegam de três sistemas legados por arquivo. O time de operações abre chamado
quando um lançamento fica sem par. Prazo: antes do fechamento do trimestre."""
ANTIGOS = [
    ("suposicao", "Supus que a fila é um RabbitMQ gerenciado que a empresa já opera."),
    ("suposicao", "Supus que o pico de 1,2 milhão de lançamentos se concentra em poucas horas."),
    ("critica", "O card não diz o que acontece com a conciliação se a fila ficar indisponível."),
    ("critica", "Não há critério de aceite que diga em quanto tempo um lançamento é conciliado."),
    ("pergunta", "Por quanto tempo o lote noturno e a fila vão rodar em paralelo?"),
    ("pergunta", "Quem trata os lançamentos que ficam sem par?"),
]


def cadastros():
    agente = Agente(
        nome="Analista",
        descricao="Analisa o card.",
        instrucoes="Você analisa cards de arquitetura e aponta o que falta e o que é arriscado.",
        fontes={"mandates": False, "jira": False, "confluence": None},
        escolher_skills=False,
        artefatos=[],
        nivel="rapido",
        skills=[],
    )
    fase = {
        "nome": "Análise",
        "agente": 1,
        "instrucao": "Registre as suposições, as críticas e as perguntas que o card pede, cada uma "
        "pela ferramenta registrar. Cubra fila, volume, falhas, segurança, dados e operação. "
        "Termine com um resumo de duas frases.",
        "artefatos": [],
        "portao": None,
    }
    fluxo = Workflow(nome="Medição", descricao="Medição.", fases=[fase])
    return (
        Cadastro[Agente](numero=1, codigo="1", versao=1, em=AGORA, conteudo=agente),
        Cadastro[Workflow](numero=1, codigo="W1", versao=1, em=AGORA, conteudo=fluxo),
    )


def interrompida(fluxo):
    e = ex.nova(1, fluxo, "PSR-482", "", "colado", AGORA)
    e = ex.card_lido(ex.comecar(e, AGORA), AGORA, CARD.splitlines()[0], CARD)
    e = ex.comecar_fase(e, AGORA, 0, ex.Autor(numero=1, versao=1, nome="Analista"))
    for tipo, texto in ANTIGOS:
        e = ex.registrar(e, AGORA, 0, tipo, texto, "Analista")
    return ex.retomar(ex.interromper(e, AGORA), AGORA, {1})


def observar(chamadas):
    """Anota cada chamada de registrar e o que a plataforma respondeu, sem mudar nada."""
    original = ex.ferramenta_de_registro

    def com_log(*a, **k):
        f = original(*a, **k)

        def handler(entrada):
            try:
                saida = f.handler(entrada)
            except OutputError as exc:
                chamadas.append({**entrada.model_dump(), "recusa": str(exc)})
                raise
            chamadas.append({**entrada.model_dump(), "resposta": saida})
            return saida

        return Ferramenta(f.nome, f.descricao, f.entrada, handler)

    ex.ferramenta_de_registro = com_log
    return original


def rodada(abrir_provedor):
    agente, fluxo = cadastros()
    chamadas = []
    original = observar(chamadas)
    banco = None
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
            banco = abrir(Path(pasta))
            ambiente = ex.Ambiente(
                agente=agentes.Ambiente(
                    skills=list,
                    fontes=agentes.Fontes(mandates=list, site=lambda: None),
                    modelo=lambda: ACESSO,
                    abrir=abrir_provedor,
                    porta_mcp=PORTA_MCP,
                    artefatos=Artefatos(banco),
                ),
                agentes={1: agente}.get,
            )
            fim = ex.executar(
                ex.Acompanhamento(interrompida(fluxo), lambda _: None), None, ambiente
            )
            banco.dispose()
    finally:
        ex.ferramenta_de_registro = original
    return {
        "estado": fim.estado,
        "motivo": fim.motivo,
        "novos": [
            {"codigo": r.codigo, "tipo": r.tipo, "texto": r.texto}
            for r in fim.registros[len(ANTIGOS) :]
        ],
        "chamadas": chamadas,
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rodadas", type=int, default=5)
    p.add_argument("--saida", type=Path, default=Path("resultado.json"))
    o = p.parse_args()
    ponte = Ponte(
        claude=[achar_claude("claude")],
        raiz=raiz_padrao(),
        token=secrets.token_urlsafe(32),
        limite=2,
        prazo=600,
        portas_mcp=frozenset({PORTA_MCP}),
    )
    servidor = ServidorDaPonte("127.0.0.1", 0, ponte)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()

    @contextmanager
    def abrir_provedor(acesso, ao_esperar):
        with ponte_client(servidor.url, ponte.token) as http:
            escuta = Escuta("127.0.0.1", PORTA_MCP)
            yield ProvedorHeadless(TransportePonte(http), NIVEIS_DO_CLAUDE, escuta)

    resultados = []
    try:
        for n in range(o.rodadas):
            r = rodada(abrir_provedor)
            resultados.append(r)
            dados = {"antigos": ANTIGOS, "rodadas": resultados}
            texto = json.dumps(dados, ensure_ascii=False, indent=1)
            o.saida.write_text(texto, encoding="utf-8")
            recusas = sum("recusa" in c for c in r["chamadas"])
            novos = len(r["novos"])
            print(f"rodada {n + 1}: {r['estado']}, {novos} novos, {recusas} recusas", flush=True)
    finally:
        ponte.encerrar()
        servidor.shutdown()
        servidor.server_close()


if __name__ == "__main__":
    main()
