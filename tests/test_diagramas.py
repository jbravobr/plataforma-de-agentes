"""Os conversores do modelo de diagrama para Mermaid e draw.io: o texto exato dos casos de
referência, o XML no formato mxGraph, a posição das caixas e as recusas na fronteira.
O teste de navegador (test_telas_artefatos) desenha os mesmos casos com o Mermaid de verdade."""

import html
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from itertools import pairwise
from pathlib import Path

import pytest
from casos_de_diagrama import C4, CASOS, EMARANHADO, FLUXO, SEQUENCIA
from pydantic import TypeAdapter, ValidationError

from plataforma.diagramas import FAIXA_MINIMA_DO_TITULO, Diagrama, para_drawio, para_mermaid

LER = TypeAdapter(Diagrama)

MERMAID_DO_FLUXO = """flowchart LR
  n_ADQ["Adquirentes"]
  n_ING["Ingestão de liquidação"]
  n_FILA[["Fila 'liquidações' ＜RabbitMQ＞; item ＃1;"]]
  n_CON["Worker de conciliação"]
  n_CASOU{"Casou com a transação?"}
  n_RAZ[("Razão de pagamentos")]
  n_end["Recebíveis"]
  subgraph f_PAG["Domínio de Pagamentos"]
    n_ING
    n_FILA
    n_CON
    n_CASOU
    n_RAZ
  end
  n_ADQ -->|"arquivo de liquidação"| n_ING
  n_ING -.->|"1 mensagem por linha"| n_FILA
  n_FILA -.-> n_CON
  n_CON --> n_CASOU
  n_CASOU -->|"sim"| n_RAZ
  n_CASOU -.->|"não, de novo em 15 min"| n_FILA
  n_RAZ -.->|"PagamentoConciliado"| n_end
  classDef externo stroke-dasharray: 6 4
  class n_ADQ,n_end externo
"""

MERMAID_DO_C4 = """C4Container
  Person(e_fin, "Analista financeiro", "Trata as exceções")
  System_Ext(e_adq, "Adquirentes", "Enviam o arquivo de liquidação")
  System_Ext(e_rec, "Recebíveis", "Consome PagamentoConciliado")
  System_Boundary(f_pag, "Domínio de Pagamentos") {
    Container(e_ing, "Ingestão de liquidação", "Java, Spring", "Publica uma mensagem por linha")
    ContainerQueue(e_fila, "Fila 'liquidações' ＜RabbitMQ＞; item ＃1;", "RabbitMQ", "")
    Container(e_con, "Worker de conciliação", "Java, Spring", "Casa liquidação e transação")
    ContainerDb(e_raz, "Razão de pagamentos", "PostgreSQL", "")
  }
  Rel(e_adq, e_ing, "Arquivo", "SFTP")
  Rel(e_ing, e_fila, "Publica")
  Rel(e_fila, e_con, "Entrega", "AMQP")
  Rel(e_con, e_raz, "Lê e grava")
  Rel(e_con, e_rec, "PagamentoConciliado", "Kafka")
  Rel(e_fin, e_raz, "Consulta as exceções", "HTTPS")
  UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
"""

MERMAID_DA_SEQUENCIA = """sequenceDiagram
  autonumber
  participant p_ADQ as Adquirente
  participant p_ING as Ingestão
  participant p_FILA as Fila conciliacao#59; RabbitMQ
  participant p_CON as Worker de conciliação
  participant p_REC as Recebíveis
  actor p_FIN as Analista financeiro
  p_ADQ->>p_ING: arquivo de liquidação (SFTP)
  p_ING-)p_FILA: Fila "liquidações" <RabbitMQ>#59; item #35;1#59;
  p_ING-->>p_ADQ: recebido
  alt casou com a transação
    p_CON->>p_CON: marca conciliada
    p_CON-)p_REC: PagamentoConciliado
  else divergência
    p_CON-)p_FIN: exceção no painel
  end
"""


@pytest.mark.parametrize(
    ("caso", "esperado"),
    [(FLUXO, MERMAID_DO_FLUXO), (C4, MERMAID_DO_C4), (SEQUENCIA, MERMAID_DA_SEQUENCIA)],
    ids=["fluxo", "c4", "sequencia"],
)
def test_the_reference_cases_become_this_exact_mermaid(caso, esperado):
    diagrama = LER.validate_python(caso)
    assert para_mermaid(diagrama) == esperado
    # O mesmo modelo, relido do JSON que o banco guarda, dá o mesmo texto.
    assert para_mermaid(LER.validate_json(LER.dump_json(diagrama))) == esperado


# --- draw.io --------------------------------------------------------------------------------


def _celulas(xml: str) -> dict[str, ET.Element]:
    arquivo = ET.fromstring(xml)
    assert arquivo.tag == "mxfile"
    (pagina,) = arquivo.findall("diagram")
    (modelo,) = pagina.findall("mxGraphModel")
    (raiz,) = modelo.findall("root")
    celulas = raiz.findall("mxCell")
    ids = [c.get("id") for c in celulas]
    assert len(ids) == len(set(ids)), "id repetido no draw.io"
    assert celulas[0].attrib == {"id": "0"}
    assert celulas[1].attrib == {"id": "1", "parent": "0"}
    return {c.get("id"): c for c in celulas}


def _caixas(celulas: dict[str, ET.Element]) -> dict[str, tuple[float, float, float, float]]:
    """A caixa de cada vértice na folha, somando a posição da caixa-mãe."""

    def caixa(id_: str) -> tuple[float, float, float, float]:
        celula = celulas[id_]
        (g,) = celula.findall("mxGeometry")
        x, y, w, h = (float(g.get(k)) for k in ("x", "y", "width", "height"))
        pai = celula.get("parent")
        if pai != "1":
            px, py, _, _ = caixa(pai)
            x, y = x + px, y + py
        return x, y, w, h

    return {i: caixa(i) for i, c in celulas.items() if c.get("vertex") == "1"}


def _sobrepoe(a, b) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _dentro(a, b) -> bool:
    return (
        b[0] <= a[0] and b[1] <= a[1] and a[0] + a[2] <= b[0] + b[2] and a[1] + a[3] <= b[1] + b[3]
    )


@pytest.mark.parametrize("tipo", list(CASOS))
def test_the_drawio_file_is_well_formed_mxgraph(tipo):
    celulas = _celulas(para_drawio(LER.validate_python(CASOS[tipo])))
    for id_, celula in list(celulas.items())[2:]:
        assert celula.get("parent") in celulas, id_
        assert (celula.get("vertex") == "1") != (celula.get("edge") == "1"), id_
        (geometria,) = celula.findall("mxGeometry")
        assert geometria.get("as") == "geometry"
        if celula.get("edge") == "1":
            assert geometria.get("relative") == "1"
            for ponta in ("source", "target"):
                if celula.get(ponta) is not None:
                    assert celulas[celula.get(ponta)].get("vertex") == "1", id_
            ligada = celula.get("source") is not None and celula.get("target") is not None
            soltas = {p.get("as") for p in geometria.findall("mxPoint")}
            assert ligada or soltas == {"sourcePoint", "targetPoint"}, id_
        else:
            assert all(float(geometria.get(k)) >= 0 for k in ("x", "y", "width", "height"))


@pytest.mark.parametrize("direcao", ["LR", "TB"])
def test_the_flow_layout_keeps_boxes_apart_and_each_boundary_around_its_members(direcao):
    caso = {**FLUXO, "direcao": direcao}
    caso["fronteiras"] = [
        *FLUXO["fronteiras"],
        {"id": "FORA", "rotulo": "Fora do domínio", "membros": ["ADQ", "end"]},
    ]
    celulas = _celulas(para_drawio(LER.validate_python(caso)))
    caixas = _caixas(celulas)
    nos = {i: c for i, c in caixas.items() if i.startswith("n-")}
    assert set(nos) == {f"n-{n['id']}" for n in FLUXO["nos"]}
    pares = [(a, b) for a in nos for b in nos if a < b]
    assert not [p for p in pares if _sobrepoe(nos[p[0]], nos[p[1]])]
    for fronteira in caso["fronteiras"]:
        caixa = caixas[f"f-{fronteira['id']}"]
        membros = {f"n-{m}" for m in fronteira["membros"]}
        assert all(_dentro(nos[m], caixa) for m in membros)
        assert not [i for i in nos if i not in membros and _sobrepoe(nos[i], caixa)]
        assert all(celulas[m].get("parent") == f"f-{fronteira['id']}" for m in membros)
    ligacoes = [c for c in celulas.values() if c.get("edge") == "1"]
    assert [(c.get("source"), c.get("target")) for c in ligacoes] == [
        (f"n-{lig['de']}", f"n-{lig['para']}") for lig in FLUXO["ligacoes"]
    ]


def test_the_c4_drawio_names_each_element_with_its_type_and_technology():
    celulas = _celulas(para_drawio(LER.validate_python(C4)))
    assert celulas["e-ing"].get("value") == (
        "<b>Ingestão de liquidação</b><br>[Contêiner: Java, Spring]<br>"
        "Publica uma mensagem por linha"
    )
    assert celulas["e-fila"].get("value") == (
        '<b>Fila "liquidações" &lt;RabbitMQ&gt;; item #1;</b><br>[Fila: RabbitMQ]'
    )
    assert (
        celulas["e-fin"].get("value")
        == "<b>Analista financeiro</b><br>[Pessoa]<br>Trata as exceções"
    )
    assert celulas["r-1"].get("value") == "Arquivo<br>[SFTP]"
    caixas = _caixas(celulas)
    elementos = [i for i in caixas if i.startswith("e-")]
    assert not [
        (a, b) for a in elementos for b in elementos if a < b and _sobrepoe(caixas[a], caixas[b])
    ]


def test_the_sequence_drawio_draws_messages_in_order_between_the_lifelines():
    celulas = _celulas(para_drawio(LER.validate_python(SEQUENCIA)))
    vidas = {i: c for i, c in celulas.items() if i.startswith("p-")}
    assert all("shape=umlLifeline" in c.get("style") for c in vidas.values())
    assert "participant=umlActor" in vidas["p-FIN"].get("style")
    mensagens = [c for i, c in celulas.items() if i.startswith("m-")]
    assert [c.get("value") for c in mensagens] == [
        "1. arquivo de liquidação (SFTP)",
        '2. Fila "liquidações" &lt;RabbitMQ&gt;; item #1;',
        "3. recebido",
        "4. marca conciliada",
        "5. PagamentoConciliado",
        "6. exceção no painel",
    ]
    alturas = [float(c.find("mxGeometry/mxPoint").get("y")) for c in mensagens]
    assert alturas == sorted(alturas) and len(set(alturas)) == len(alturas)
    (quadro,) = [c for i, c in celulas.items() if i.startswith("b-")]
    assert quadro.get("value") == "alt" and "shape=umlFrame" in quadro.get("style")
    rotulos = [c.get("value") for i, c in celulas.items() if i.startswith("c-")]
    assert rotulos == ["[casou com a transação]", "[divergência]"]


# --- draw.io: a linha de cada ligação -------------------------------------------------------

# Os casos com ligações entre caixas, nas duas direções do fluxo.
COM_LIGACOES = {
    "fluxo-LR": FLUXO,
    "fluxo-TB": {**FLUXO, "direcao": "TB"},
    "c4": C4,
    "emaranhado-LR": EMARANHADO,
    "emaranhado-TB": {**EMARANHADO, "direcao": "TB"},
}

Ponto = tuple[float, float]


def _estilo(celula: ET.Element) -> dict[str, str]:
    return dict(p.split("=", 1) for p in celula.get("style", "").split(";") if "=" in p)


def _porta(estilo: dict[str, str], caixa, papel: str) -> Ponto:
    """Onde a linha toca a caixa, como o draw.io calcula com o perímetro desligado: a fração
    da caixa (exitX, exitY) mais o deslocamento em pixels (exitDx, exitDy)."""
    x, y, w, h = caixa
    return (
        x + w * float(estilo[f"{papel}X"]) + float(estilo.get(f"{papel}Dx", 0)),
        y + h * float(estilo[f"{papel}Y"]) + float(estilo.get(f"{papel}Dy", 0)),
    )


def _linha(aresta: ET.Element, caixas) -> list[Ponto] | str:
    """A linha que o draw.io desenha: porta de saída, pontos do caminho e porta de entrada,
    ligados em reta. Se o arquivo deixa a rota ou a porta por conta do draw.io, devolve o
    motivo: aí a linha desenhada não está no arquivo e não dá para conferir."""
    estilo = _estilo(aresta)
    if estilo.get("edgeStyle", "none") != "none":
        return f"edgeStyle={estilo['edgeStyle']}: o draw.io traça a rota sozinho"
    for papel in ("exit", "entry"):
        if not {f"{papel}X", f"{papel}Y"} <= estilo.keys():
            return f"sem {papel}X e {papel}Y: o draw.io escolhe onde a linha toca a caixa"
        if estilo.get(f"{papel}Perimeter") != "0":
            return f"sem {papel}Perimeter=0: o draw.io leva a porta para o contorno"
    caminho = [
        (float(p.get("x")), float(p.get("y")))
        for p in aresta.findall("mxGeometry/Array[@as='points']/mxPoint")
    ]
    saida = _porta(estilo, caixas[aresta.get("source")], "exit")
    return [saida, *caminho, _porta(estilo, caixas[aresta.get("target")], "entry")]


def _atravessa(p: Ponto, q: Ponto, caixa) -> bool:
    """O segmento p-q passa pelo interior da caixa. Correr pela borda não conta."""
    x, y, w, h = caixa
    t0, t1 = 0.0, 1.0
    for inicio, passo, menor, maior in (
        (p[0], q[0] - p[0], x, x + w),
        (p[1], q[1] - p[1], y, y + h),
    ):
        if passo == 0:
            if not menor < inicio < maior:
                return False
            continue
        a, b = (menor - inicio) / passo, (maior - inicio) / passo
        t0, t1 = max(t0, min(a, b)), min(t1, max(a, b))
    return t0 < t1


def _sobrepostos(segmentos: list[tuple[str, Ponto, Ponto]]) -> list[str]:
    """Os pares de ligações diferentes com segmentos que correm um sobre o outro."""
    achados = []
    for n, (a, p, q) in enumerate(segmentos):
        for b, r, s in segmentos[n + 1 :]:
            for fixo in (0, 1):
                livre = 1 - fixo
                if a == b or not p[fixo] == q[fixo] == r[fixo] == s[fixo]:
                    continue
                comeco = max(min(p[livre], q[livre]), min(r[livre], s[livre]))
                fim = min(max(p[livre], q[livre]), max(r[livre], s[livre]))
                if comeco < fim:
                    achados.append(f"{a} e {b} correm juntas em {p}-{q} e {r}-{s}")
    return achados


@pytest.mark.parametrize("caso", list(COM_LIGACOES))
def test_no_drawio_line_crosses_a_box_that_is_not_one_of_its_ends(caso):
    celulas = _celulas(para_drawio(LER.validate_python(COM_LIGACOES[caso])))
    caixas = _caixas(celulas)
    # A fronteira não conta: a linha cruza a borda dela para chegar a um membro.
    nos = {i: c for i, c in caixas.items() if "container=1" not in celulas[i].get("style")}
    problemas: list[str] = []
    segmentos: list[tuple[str, Ponto, Ponto]] = []
    for id_, aresta in celulas.items():
        if aresta.get("edge") != "1":
            continue
        linha = _linha(aresta, caixas)
        if isinstance(linha, str):
            problemas.append(f"{id_}: {linha}")
            continue
        pontas = {aresta.get("source"), aresta.get("target")}
        for p, q in pairwise(linha):
            if p[0] != q[0] and p[1] != q[1]:
                problemas.append(f"{id_}: o segmento {p}-{q} não é horizontal nem vertical")
            problemas += [
                f"{id_}: o segmento {p}-{q} atravessa {no}"
                for no, caixa in nos.items()
                if no not in pontas and _atravessa(p, q, caixa)
            ]
            segmentos.append((id_, p, q))
    problemas += _sobrepostos(segmentos)
    assert not problemas, "\n".join(problemas)


def _faixa_do_titulo(celula: ET.Element, caixa):
    """Onde o draw.io escreve o título da fronteira: a faixa de cima, de lado a lado, porque com
    whiteSpace=wrap um título longo quebra na largura da caixa. Com horizontal=0 o texto gira
    e a faixa passa para a esquerda, de cima a baixo."""
    x, y, w, h = caixa
    if _estilo(celula).get("horizontal") == "0":
        return (x, y, FAIXA_MINIMA_DO_TITULO, h)
    return (x, y, w, FAIXA_MINIMA_DO_TITULO)


# O que o draw.io desenhou (viewer.diagrams.net): a espessura do texto do título, com a fonte de
# 12 px em negrito, quando ele quebra no comprimento da caixa. O texto começa a 2 px da borda.
LINHA_DO_DRAWIO = 14.4
LARGURA_DE_GESTAO = 50
TITULO_DE_60 = "Domínio de Pagamentos, Conciliação e Liquidação de Recebíveis"
TITULOS_MEDIDOS = [
    ("fluxo-LR", "Domínio de Pagamentos Digitais", 29),
    ("fluxo-LR", "Sistema de Conciliação de Pagamentos", 43),
    ("fluxo-LR", "Domínio de Pagamentos e Conciliação Financeira", 58),
    ("fluxo-LR", TITULO_DE_60, 72),
    ("fluxo-TB", TITULO_DE_60, 43),
    ("c4", TITULO_DE_60, 43),
]


@pytest.mark.parametrize(("caso", "rotulo", "espessura"), TITULOS_MEDIDOS)
def test_no_drawio_line_or_box_touches_a_boundary_title_that_wraps(caso, rotulo, espessura):
    modelo = COM_LIGACOES[caso]
    modelo = {**modelo, "fronteiras": [{**f, "rotulo": rotulo} for f in modelo["fronteiras"]]}
    celulas = _celulas(para_drawio(LER.validate_python(modelo)))
    caixas = _caixas(celulas)
    (fronteira,) = [i for i in caixas if "container=1" in celulas[i].get("style")]
    x, y, w, h = caixas[fronteira]
    deitado = _estilo(celulas[fronteira]).get("horizontal") == "0"
    texto = (x, y, 2 + espessura, h) if deitado else (x, y, w, 2 + espessura)
    tocam = [i for i, c in caixas.items() if i != fronteira and _sobrepoe(c, texto)]
    tocam += [
        f"{id_}: {p}-{q}"
        for id_, aresta in celulas.items()
        if aresta.get("edge") == "1"
        for p, q in pairwise(_linha(aresta, caixas))
        if _atravessa(p, q, texto)
    ]
    assert not tocam


def test_a_boundary_title_that_breaks_at_the_hyphen_pushes_the_lines_out():
    modelo = {
        "tipo": "fluxo",
        "titulo": "t",
        "direcao": "LR",
        "nos": [{"id": i, "rotulo": i, "forma": "processo"} for i in "ABM"],
        "ligacoes": [{"de": de, "para": "M", "rotulo": None, "assincrona": False} for de in "AB"],
        "fronteiras": [
            {
                "id": "F",
                "rotulo": "payment-reconciliation-service ledger-posting-service",
                "membros": ["M"],
            }
        ],
    }
    celulas = _celulas(para_drawio(LER.validate_python(modelo)))
    caixas = _caixas(celulas)
    x, y, _, h = caixas["f-F"]
    linhas_no_navegador = 4
    texto = (x, y, 2 + linhas_no_navegador * LINHA_DO_DRAWIO, h)
    assert not [
        id_
        for id_, aresta in celulas.items()
        if aresta.get("edge") == "1"
        for p, q in pairwise(_linha(aresta, caixas))
        if _atravessa(p, q, texto)
    ]


@pytest.mark.parametrize("caso", list(COM_LIGACOES))
@pytest.mark.parametrize("palavras", [1, 4, 8, 12, 17])
def test_a_longer_boundary_title_pushes_every_line_out_of_its_lines(caso, palavras):
    modelo = COM_LIGACOES[caso]
    rotulo = " ".join(["Gestão"] * palavras)
    modelo = {**modelo, "fronteiras": [{**f, "rotulo": rotulo} for f in modelo["fronteiras"]]}
    celulas = _celulas(para_drawio(LER.validate_python(modelo)))
    caixas = _caixas(celulas)
    cruzam = []
    for f, (x, y, w, h) in caixas.items():
        if "container=1" not in celulas[f].get("style"):
            continue
        deitado = _estilo(celulas[f]).get("horizontal") == "0"
        por_linha = int(((h - 2) if deitado else (w - 10)) // LARGURA_DE_GESTAO)
        espessura = 2 + LINHA_DO_DRAWIO * -(-palavras // por_linha)
        texto = (x, y, espessura, h) if deitado else (x, y, w, espessura)
        cruzam += [
            f"{id_} cruza o título de {f}"
            for id_, aresta in celulas.items()
            if aresta.get("edge") == "1"
            for p, q in pairwise(_linha(aresta, caixas))
            if _atravessa(p, q, texto)
        ]
        cruzam += [i for i, c in caixas.items() if i != f and _sobrepoe(c, texto)]
    assert not cruzam


# A faixa do título fica de frente para o vão de onde chegam as linhas, e elas entram depois
# dela: abaixo no TB, à direita no LR.
@pytest.mark.parametrize("caso", list(COM_LIGACOES))
def test_no_drawio_line_crosses_the_title_of_a_boundary(caso):
    celulas = _celulas(para_drawio(LER.validate_python(COM_LIGACOES[caso])))
    caixas = _caixas(celulas)
    titulos = {
        i: _faixa_do_titulo(celulas[i], caixa)
        for i, caixa in caixas.items()
        if "container=1" in celulas[i].get("style")
    }
    cruzam = [
        f"{id_}: o segmento {p}-{q} atravessa o título de {f}"
        for id_, aresta in celulas.items()
        if aresta.get("edge") == "1"
        for p, q in pairwise(_linha(aresta, caixas))
        for f, faixa in titulos.items()
        if _atravessa(p, q, faixa)
    ]
    assert not cruzam, "\n".join(cruzam)


@pytest.mark.parametrize("caso", list(COM_LIGACOES))
def test_the_same_model_gives_the_same_drawio_byte_for_byte(caso):
    modelo = LER.validate_python(COM_LIGACOES[caso])
    xml = para_drawio(modelo)
    assert para_drawio(modelo) == xml
    assert para_drawio(LER.validate_json(LER.dump_json(modelo))) == xml


GERAR_EM_OUTRO_PROCESSO = """
import json, sys
from pydantic import TypeAdapter
from plataforma.diagramas import Diagrama, para_drawio
casos = json.load(sys.stdin)
ler = TypeAdapter(Diagrama)
print(json.dumps({k: para_drawio(ler.validate_python(c)) for k, c in casos.items()}))
"""


def test_the_drawio_does_not_depend_on_the_process_hash_seed():
    # A ordem de um set de textos muda com o PYTHONHASHSEED; o arquivo não pode mudar junto.
    esperado = {k: para_drawio(LER.validate_python(c)) for k, c in COM_LIGACOES.items()}
    for semente in ("0", "1"):
        saida = subprocess.run(
            [sys.executable, "-c", GERAR_EM_OUTRO_PROCESSO],
            input=json.dumps(COM_LIGACOES),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONHASHSEED": semente, "PYTHONIOENCODING": "utf-8"},
            cwd=Path(__file__).parent,
            check=True,
        )
        assert json.loads(saida.stdout) == esperado, semente


# --- Recusas na fronteira -------------------------------------------------------------------


def _recusa(caso) -> str:
    with pytest.raises(ValidationError) as erro:
        LER.validate_python(caso)
    return str(erro.value)


def test_a_link_to_a_missing_node_is_refused_with_the_reason():
    caso = {
        **FLUXO,
        "ligacoes": [{"de": "ADQ", "para": "SUMIU", "rotulo": None, "assincrona": False}],
    }
    assert "a ligação 1 cita o nó SUMIU, que não está em nos" in _recusa(caso)


def test_repeated_ids_and_a_node_in_two_boundaries_are_refused():
    caso = {
        **FLUXO,
        "nos": [*FLUXO["nos"], {"id": "ING", "rotulo": "De novo", "forma": "processo"}],
        "fronteiras": [*FLUXO["fronteiras"], {"id": "B", "rotulo": "Outra", "membros": ["ING"]}],
    }
    texto = _recusa(caso)
    assert "o nó ING aparece duas vezes" in texto
    assert "ING está nas fronteiras PAG e B; use uma só" in texto


def test_a_c4_relation_and_a_boundary_must_cite_existing_elements():
    caso = {
        **C4,
        "relacoes": [{"de": "x", "para": "ing", "rotulo": "Usa", "tecnologia": None}],
        "fronteiras": [{"id": "pag", "rotulo": "Pagamentos", "membros": ["ing", "nada"]}],
    }
    texto = _recusa(caso)
    assert "a relação 1 cita x, que não está em elementos" in texto
    assert "a fronteira pag cita nada, que não está em elementos" in texto


def test_a_message_inside_a_block_must_cite_a_participant_and_opt_has_one_branch():
    mensagem = {
        "tipo": "mensagem",
        "de": "CON",
        "para": "NINGUEM",
        "texto": "x",
        "seta": "sincrona",
    }
    ramo = {"condicao": "sempre", "mensagens": [mensagem]}
    caso = {**SEQUENCIA, "passos": [{"tipo": "bloco", "operador": "alt", "ramos": [ramo]}]}
    assert "a mensagem 1 cita NINGUEM, que não está em participantes" in _recusa(caso)
    caso = {**SEQUENCIA, "passos": [{"tipo": "bloco", "operador": "opt", "ramos": [ramo, ramo]}]}
    assert "o bloco opt tem um ramo só" in _recusa(caso)


@pytest.mark.parametrize("id_", ["1ING", "ING-1", "", "a" * 41, "ção"])
def test_an_id_outside_the_pattern_is_refused(id_):
    caso = {
        **FLUXO,
        "nos": [{"id": id_, "rotulo": "X", "forma": "processo"}],
        "ligacoes": [],
        "fronteiras": [],
    }
    assert "String should match pattern" in _recusa(caso)


def test_labels_are_one_trimmed_line_and_cannot_be_empty():
    caso = {
        **FLUXO,
        "nos": [{"id": "A", "rotulo": "  dois\n  andares  ", "forma": "processo"}],
        "ligacoes": [],
        "fronteiras": [],
    }
    assert LER.validate_python(caso).nos[0].rotulo == "dois andares"
    caso["nos"][0]["rotulo"] = " \n "
    assert "escreva o texto, ele não pode ficar vazio" in _recusa(caso)
    caso["nos"][0]["rotulo"] = "\ud800"
    assert "UTF-8" in _recusa(caso) or "caractere" in _recusa(caso)


# Um rótulo vem do LLM, que lê o Jira e o Confluence. No Mermaid, %%{init: ...}%% em qualquer
# ponto do texto vira diretiva e muda a configuração do desenho, inclusive o CSS.
INJECAO = '%%{init: {"themeCSS": "body{display:none}"}}%%'
HTML = "<img src=x onerror=alert(1)> & <b>"
CAMPOS_DE_TEXTO = {"rotulo", "texto", "condicao", "tecnologia", "descricao"}


def _com_texto(dado, texto):
    """O caso com `texto` em todo campo que vira texto do desenho."""
    if isinstance(dado, dict):
        return {
            k: texto if k in CAMPOS_DE_TEXTO and v is not None else _com_texto(v, texto)
            for k, v in dado.items()
        }
    if isinstance(dado, list):
        return [_com_texto(v, texto) for v in dado]
    return dado


@pytest.mark.parametrize("tipo", list(CASOS))
def test_a_mermaid_directive_in_a_label_comes_out_neutralized(tipo):
    mermaid = para_mermaid(LER.validate_python(_com_texto(CASOS[tipo], INJECAO)))

    assert "%" not in mermaid
    assert "{init" in mermaid


@pytest.mark.parametrize("tipo", list(CASOS))
def test_a_label_with_a_directive_or_html_is_literal_text_in_the_drawio(tipo):
    for texto in (INJECAO, HTML):
        xml = para_drawio(LER.validate_python(_com_texto(CASOS[tipo], texto)))
        # html=1: o draw.io lê o valor como HTML; o texto tem de chegar escapado uma vez.
        valores = [
            c.get("value", "")
            for c in ET.fromstring(xml).iter("mxCell")
            if "html=1" in c.get("style", "")
        ]
        assert not [v for v in valores if "<img" in v]
        assert any(texto in html.unescape(v) for v in valores), texto
