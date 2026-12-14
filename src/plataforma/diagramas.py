"""O modelo estruturado dos diagramas e a conversão dele em Mermaid e em draw.io.

O agente descreve o diagrama por este modelo e nunca escreve Mermaid nem XML. O modelo é
validado na fronteira (ids, referências e tamanhos). Depois, funções puras o convertem: a mesma
entrada dá sempre o mesmo texto.

Formato dos dados. Diagrama é uma união pelo `tipo`:
- Fluxo{tipo="fluxo", titulo, direcao LR|TB, nos[No{id, rotulo, forma}],
  ligacoes[Ligacao{de, para, rotulo, assincrona}], fronteiras[Fronteira{id, rotulo, membros}]}.
- C4{tipo="c4", titulo, elementos[ElementoC4{id, tipo, rotulo, tecnologia, descricao}],
  relacoes[RelacaoC4{de, para, rotulo, tecnologia}], fronteiras[Fronteira]}, no nível de
  contêiner.
- Sequencia{tipo="sequencia", titulo, participantes[Participante{id, rotulo, ator}],
  passos[Mensagem{tipo="mensagem", de, para, texto, seta} |
  Bloco{tipo="bloco", operador, ramos[Ramo{condicao, mensagens}]}]}. Um bloco não tem outro
  bloco dentro.

No Mermaid, os ids ganham prefixo (n_, e_, p_, f_): um id do modelo como `end` não vira palavra
da sintaxe. Os textos passam pelo escape de cada contexto, medido no Chrome com o Mermaid 12: no
fluxo e no C4, as entidades #quot; e #35; saem cruas e as tags somem, então aspas e sinais de
menor e maior viram caracteres parecidos; na sequência, as entidades funcionam e o ; quebra o
parse."""

import html
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from typing import Annotated, Literal, TypeAlias

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from plataforma.configuracoes import utf8


class _Formato(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


def _linha(maximo: int) -> AfterValidator:
    def validar(texto: str) -> str:
        texto = utf8(" ".join(texto.split()))
        if not texto:
            raise ValueError("escreva o texto, ele não pode ficar vazio")
        if len(texto) > maximo:
            raise ValueError(f"use até {maximo} caracteres")
        return texto

    return AfterValidator(validar)


def _opcional(maximo: int) -> AfterValidator:
    def validar(texto: str | None) -> str | None:
        texto = utf8(" ".join((texto or "").split()))
        if len(texto) > maximo:
            raise ValueError(f"use até {maximo} caracteres")
        return texto or None

    return AfterValidator(validar)


Id = Annotated[
    str,
    Field(
        pattern=r"^[A-Za-z][A-Za-z0-9_]{0,39}$",
        description="Identificador curto: letras, números e _, começando por letra, como ING.",
    ),
]
Titulo = Annotated[str, _linha(200)]
Rotulo = Annotated[str, _linha(120)]
Texto = Annotated[str, _linha(300)]
Opcional = Annotated[str | None, _opcional(300)]


def _repetidos(ids: list[str]) -> list[str]:
    vistos: set[str] = set()
    return [i for i in ids if i in vistos or vistos.add(i)]


def _conferir(erros: list[str]) -> None:
    if erros:
        raise ValueError("; ".join(erros))


class Fronteira(_Formato):
    id: Id
    rotulo: Rotulo = Field(description="O nome da fronteira, como Domínio de Pagamentos.")
    membros: list[Id] = Field(
        min_length=1, max_length=60, description="Os ids do que fica dentro da fronteira."
    )


def _fronteiras(fronteiras: list[Fronteira], existentes: set[str], de: str) -> list[str]:
    erros = [f"a fronteira {i} aparece duas vezes" for i in _repetidos([f.id for f in fronteiras])]
    dono: dict[str, str] = {}
    for f in fronteiras:
        for membro in f.membros:
            if membro not in existentes:
                erros.append(f"a fronteira {f.id} cita {membro}, que não está em {de}")
            elif membro in dono:
                erros.append(f"{membro} está nas fronteiras {dono[membro]} e {f.id}; use uma só")
            else:
                dono[membro] = f.id
    return erros


# --- Fluxo ----------------------------------------------------------------------------------

Forma = Literal["processo", "decisao", "banco", "fila", "inicio_fim", "externo"]


class No(_Formato):
    id: Id
    rotulo: Rotulo
    forma: Forma = Field(
        description="processo (passo ou serviço), decisao (pergunta com saídas), banco (dados "
        "guardados), fila (fila ou tópico), inicio_fim (começo ou fim) ou externo (sistema de "
        "fora)."
    )


class Ligacao(_Formato):
    de: Id
    para: Id
    rotulo: Annotated[str | None, _opcional(120)] = Field(
        description="O que passa pela ligação, ou null."
    )
    assincrona: bool = Field(description="true para evento ou mensagem em fila, sem espera.")


class Fluxo(_Formato):
    tipo: Literal["fluxo"] = "fluxo"
    titulo: Titulo
    direcao: Literal["LR", "TB"] = Field(description="LR da esquerda para a direita; TB de cima.")
    nos: list[No] = Field(min_length=1, max_length=60)
    ligacoes: list[Ligacao] = Field(max_length=150)
    fronteiras: list[Fronteira] = Field(max_length=12)

    @model_validator(mode="after")
    def _referencias(self) -> "Fluxo":
        ids = [n.id for n in self.nos]
        erros = [f"o nó {i} aparece duas vezes" for i in _repetidos(ids)]
        for n, ligacao in enumerate(self.ligacoes, 1):
            for ponta in (ligacao.de, ligacao.para):
                if ponta not in ids:
                    erros.append(f"a ligação {n} cita o nó {ponta}, que não está em nos")
        _conferir(erros + _fronteiras(self.fronteiras, set(ids), "nos"))
        return self


# --- C4 -------------------------------------------------------------------------------------

TipoC4 = Literal["pessoa", "sistema", "sistema_externo", "conteiner", "banco", "fila"]


class ElementoC4(_Formato):
    id: Id
    tipo: TipoC4 = Field(
        description="pessoa, sistema, sistema_externo, conteiner (aplicação ou serviço), banco "
        "ou fila."
    )
    rotulo: Rotulo
    tecnologia: Annotated[str | None, _opcional(80)] = Field(
        description="A tecnologia do contêiner, banco ou fila, como Java, Spring; ou null."
    )
    descricao: Opcional = Field(description="O que o elemento faz, em uma frase; ou null.")


class RelacaoC4(_Formato):
    de: Id
    para: Id
    rotulo: Rotulo
    tecnologia: Annotated[str | None, _opcional(80)] = Field(
        description="O protocolo, como HTTPS ou Kafka; ou null."
    )


class C4(_Formato):
    tipo: Literal["c4"] = "c4"
    titulo: Titulo
    elementos: list[ElementoC4] = Field(min_length=1, max_length=40)
    relacoes: list[RelacaoC4] = Field(max_length=100)
    fronteiras: list[Fronteira] = Field(max_length=8)

    @model_validator(mode="after")
    def _referencias(self) -> "C4":
        ids = [e.id for e in self.elementos]
        erros = [f"o elemento {i} aparece duas vezes" for i in _repetidos(ids)]
        for n, relacao in enumerate(self.relacoes, 1):
            for ponta in (relacao.de, relacao.para):
                if ponta not in ids:
                    erros.append(f"a relação {n} cita {ponta}, que não está em elementos")
        _conferir(erros + _fronteiras(self.fronteiras, set(ids), "elementos"))
        return self


# --- Sequência ------------------------------------------------------------------------------


class Participante(_Formato):
    id: Id
    rotulo: Rotulo
    ator: bool = Field(description="true para uma pessoa; false para um sistema.")


class Mensagem(_Formato):
    tipo: Literal["mensagem"] = "mensagem"
    de: Id
    para: Id
    texto: Texto
    seta: Literal["sincrona", "resposta", "assincrona"] = Field(
        description="sincrona (chamada que espera), resposta (retorno da chamada) ou assincrona "
        "(evento ou mensagem sem espera)."
    )


class Ramo(_Formato):
    condicao: Texto = Field(description="A condição do ramo, como 'casou com a transação'.")
    mensagens: list[Mensagem] = Field(min_length=1, max_length=50)


class Bloco(_Formato):
    tipo: Literal["bloco"] = "bloco"
    operador: Literal["alt", "opt", "loop", "par"] = Field(
        description="alt (caminhos alternativos, um ramo por caminho), opt (opcional, um ramo), "
        "loop (repetição, um ramo) ou par (em paralelo, um ramo por linha)."
    )
    ramos: list[Ramo] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def _um_ramo(self) -> "Bloco":
        if self.operador in ("opt", "loop") and len(self.ramos) != 1:
            raise ValueError(f"o bloco {self.operador} tem um ramo só")
        return self


Passo: TypeAlias = Annotated[Mensagem | Bloco, Field(discriminator="tipo")]


class Sequencia(_Formato):
    tipo: Literal["sequencia"] = "sequencia"
    titulo: Titulo
    participantes: list[Participante] = Field(min_length=1, max_length=20)
    passos: list[Passo] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def _referencias(self) -> "Sequencia":
        ids = [p.id for p in self.participantes]
        erros = [f"o participante {i} aparece duas vezes" for i in _repetidos(ids)]
        for n, mensagem in enumerate(_mensagens(self.passos), 1):
            for ponta in (mensagem.de, mensagem.para):
                if ponta not in ids:
                    erros.append(f"a mensagem {n} cita {ponta}, que não está em participantes")
        _conferir(erros)
        return self


def _mensagens(passos: list[Mensagem | Bloco]) -> list[Mensagem]:
    return [
        m
        for passo in passos
        for m in (
            [passo]
            if isinstance(passo, Mensagem)
            else [m for r in passo.ramos for m in r.mensagens]
        )
    ]


Diagrama: TypeAlias = Annotated[Fluxo | C4 | Sequencia, Field(discriminator="tipo")]


# --- Mermaid --------------------------------------------------------------------------------

ENTIDADE = re.compile(r"#(\w+);")
DA_SEQUENCIA = re.compile(r"[#;]")


def _rotulo(texto: str) -> str:
    """Um texto entre aspas no fluxo ou no C4."""
    texto = texto.replace('"', "'").replace("<", "＜").replace(">", "＞")
    return ENTIDADE.sub(r"＃\1;", texto)


def _da_sequencia(texto: str) -> str:
    return DA_SEQUENCIA.sub(lambda m: f"#{ord(m.group())};", texto)


FORMAS_MERMAID: dict[Forma, tuple[str, str]] = {
    "processo": ('["', '"]'),
    "decisao": ('{"', '"}'),
    "banco": ('[("', '")]'),
    "fila": ('[["', '"]]'),
    "inicio_fim": ('(["', '"])'),
    "externo": ('["', '"]'),
}


def _mermaid_fluxo(d: Fluxo) -> list[str]:
    linhas = [f"flowchart {d.direcao}"]
    for no in d.nos:
        abre, fecha = FORMAS_MERMAID[no.forma]
        linhas.append(f"  n_{no.id}{abre}{_rotulo(no.rotulo)}{fecha}")
    for f in d.fronteiras:
        linhas.append(f'  subgraph f_{f.id}["{_rotulo(f.rotulo)}"]')
        linhas += [f"    n_{m}" for m in f.membros]
        linhas.append("  end")
    for ligacao in d.ligacoes:
        seta = "-.->" if ligacao.assincrona else "-->"
        rotulo = f'|"{_rotulo(ligacao.rotulo)}"|' if ligacao.rotulo else ""
        linhas.append(f"  n_{ligacao.de} {seta}{rotulo} n_{ligacao.para}")
    externos = [n.id for n in d.nos if n.forma == "externo"]
    if externos:
        linhas.append("  classDef externo stroke-dasharray: 6 4")
        linhas.append(f"  class {','.join(f'n_{i}' for i in externos)} externo")
    return linhas


C4_MERMAID: dict[TipoC4, str] = {
    "pessoa": "Person",
    "sistema": "System",
    "sistema_externo": "System_Ext",
    "conteiner": "Container",
    "banco": "ContainerDb",
    "fila": "ContainerQueue",
}
COM_TECNOLOGIA = {"conteiner", "banco", "fila"}


def _aspas(*textos: str) -> str:
    return ", ".join(f'"{_rotulo(t)}"' for t in textos)


def _elemento_c4(e: ElementoC4) -> str:
    tecnologia = [e.tecnologia or ""] if e.tipo in COM_TECNOLOGIA else []
    return f"{C4_MERMAID[e.tipo]}(e_{e.id}, {_aspas(e.rotulo, *tecnologia, e.descricao or '')})"


def _mermaid_c4(d: C4) -> list[str]:
    linhas = ["C4Container"]
    dentro = {m: f for f in d.fronteiras for m in f.membros}
    linhas += [f"  {_elemento_c4(e)}" for e in d.elementos if e.id not in dentro]
    por_id = {e.id: e for e in d.elementos}
    for f in d.fronteiras:
        linhas.append(f'  System_Boundary(f_{f.id}, "{_rotulo(f.rotulo)}") {{')
        linhas += [f"    {_elemento_c4(por_id[m])}" for m in f.membros]
        linhas.append("  }")
    for r in d.relacoes:
        tecnologia = [r.tecnologia] if r.tecnologia else []
        linhas.append(f"  Rel(e_{r.de}, e_{r.para}, {_aspas(r.rotulo, *tecnologia)})")
    linhas.append('  UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")')
    return linhas


SETAS_MERMAID = {"sincrona": "->>", "resposta": "-->>", "assincrona": "-)"}
SEGUINTE = {"alt": "else", "par": "and"}


def _mensagem_mermaid(m: Mensagem) -> str:
    return f"p_{m.de}{SETAS_MERMAID[m.seta]}p_{m.para}: {_da_sequencia(m.texto)}"


def _mermaid_sequencia(d: Sequencia) -> list[str]:
    linhas = ["sequenceDiagram", "  autonumber"]
    for p in d.participantes:
        linhas.append(
            f"  {'actor' if p.ator else 'participant'} p_{p.id} as {_da_sequencia(p.rotulo)}"
        )
    for passo in d.passos:
        if isinstance(passo, Mensagem):
            linhas.append(f"  {_mensagem_mermaid(passo)}")
            continue
        for n, ramo in enumerate(passo.ramos):
            palavra = passo.operador if n == 0 else SEGUINTE[passo.operador]
            linhas.append(f"  {palavra} {_da_sequencia(ramo.condicao)}")
            linhas += [f"    {_mensagem_mermaid(m)}" for m in ramo.mensagens]
        linhas.append("  end")
    return linhas


def para_mermaid(d: Fluxo | C4 | Sequencia) -> str:
    match d:
        case Fluxo():
            linhas = _mermaid_fluxo(d)
        case C4():
            linhas = _mermaid_c4(d)
        case Sequencia():
            linhas = _mermaid_sequencia(d)
    return "\n".join(linhas) + "\n"


# --- draw.io --------------------------------------------------------------------------------

MARGEM = 40
FOLGA = 30
TOPO_DA_FRONTEIRA = 30
ENTRE_FAIXAS = 40


class _Folha:
    """As células de uma página do draw.io, na ordem em que entram no XML."""

    def __init__(self) -> None:
        self.celulas: list[ET.Element] = []

    def vertice(
        self, id_: str, valor: str, estilo: str, x: int, y: int, w: int, h: int, pai: str = "1"
    ) -> None:
        celula = ET.Element("mxCell", id=id_, value=valor, style=estilo, vertex="1", parent=pai)
        ET.SubElement(
            celula,
            "mxGeometry",
            x=str(x),
            y=str(y),
            width=str(w),
            height=str(h),
            attrib={"as": "geometry"},
        )
        self.celulas.append(celula)

    def aresta(
        self,
        id_: str,
        valor: str,
        estilo: str,
        de: str | None = None,
        para: str | None = None,
        pontas: tuple[tuple[int, int], tuple[int, int]] | None = None,
        pelo_caminho: tuple[tuple[int, int], ...] = (),
    ) -> None:
        ligada = {"source": de, "target": para} if de and para else {}
        celula = ET.Element(
            "mxCell", id=id_, value=valor, style=estilo, edge="1", parent="1", **ligada
        )
        geometria = ET.SubElement(celula, "mxGeometry", relative="1", attrib={"as": "geometry"})
        if pontas:
            for (x, y), papel in zip(pontas, ("sourcePoint", "targetPoint"), strict=True):
                ET.SubElement(geometria, "mxPoint", x=str(x), y=str(y), attrib={"as": papel})
        if pelo_caminho:
            caminho = ET.SubElement(geometria, "Array", attrib={"as": "points"})
            for x, y in pelo_caminho:
                ET.SubElement(caminho, "mxPoint", x=str(x), y=str(y))
        self.celulas.append(celula)

    def xml(self, titulo: str) -> str:
        arquivo = ET.Element("mxfile", host="plataforma-de-agentes")
        pagina = ET.SubElement(arquivo, "diagram", id="pagina-1", name=titulo)
        modelo = ET.SubElement(
            pagina,
            "mxGraphModel",
            grid="1",
            gridSize="10",
            guides="1",
            tooltips="1",
            connect="1",
            arrows="1",
            fold="1",
            page="0",
            pageScale="1",
            math="0",
            shadow="0",
        )
        raiz = ET.SubElement(modelo, "root")
        ET.SubElement(raiz, "mxCell", id="0")
        ET.SubElement(raiz, "mxCell", id="1", parent="0")
        raiz.extend(self.celulas)
        ET.indent(arquivo)
        return ET.tostring(arquivo, encoding="unicode") + "\n"


def _html(*partes: str) -> str:
    return "<br>".join(html.escape(p, quote=False) for p in partes if p)


def _camadas(ids: list[str], arestas: list[tuple[str, str]]) -> dict[str, int]:
    """A camada de cada nó: o caminho mais longo desde uma origem, sem as arestas que fecham
    um ciclo."""
    saidas: dict[str, list[str]] = {i: [] for i in ids}
    for de, para in arestas:
        saidas[de].append(para)
    estado: dict[str, bool] = {}
    voltas: set[tuple[str, str]] = set()
    ordem: list[str] = []

    def visitar(no: str) -> None:
        estado[no] = False
        for outro in saidas[no]:
            if estado.get(outro) is False:
                voltas.add((no, outro))
            elif outro not in estado:
                visitar(outro)
        estado[no] = True
        ordem.append(no)

    for i in ids:
        if i not in estado:
            visitar(i)
    camada = dict.fromkeys(ids, 0)
    for no in reversed(ordem):
        for outro in saidas[no]:
            if (no, outro) not in voltas:
                camada[outro] = max(camada[outro], camada[no] + 1)
    return camada


Caixa: TypeAlias = tuple[int, int, int, int]


def _distribuir(
    ids: list[str],
    arestas: list[tuple[str, str]],
    fronteiras: list[Fronteira],
    em_linha: bool,
    w: int,
    h: int,
) -> tuple[dict[str, tuple[int, int]], dict[str, Caixa]]:
    """A posição de cada nó e a caixa de cada fronteira. As camadas seguem o sentido das
    ligações; cada fronteira ocupa uma faixa própria no outro eixo, para que nenhuma caixa
    cubra um nó de fora."""
    camada = _camadas(ids, arestas)
    faixa_de = {m: n + 1 for n, f in enumerate(fronteiras) for m in f.membros}
    passo_camada = w + 140 if em_linha else h + 90
    tamanho, vao = (h, 40) if em_linha else (w, 50)
    vagas: dict[tuple[int, int], int] = {}
    lugar: dict[str, tuple[int, int]] = {}
    for i in ids:
        chave = (faixa_de.get(i, 0), camada[i])
        lugar[i] = (chave[0], vagas.get(chave, 0))
        vagas[chave] = lugar[i][1] + 1
    inicio: dict[int, int] = {}
    cursor = MARGEM
    for faixa in range(len(fronteiras) + 1):
        vagas_da_faixa = max((v for (f, _), v in vagas.items() if f == faixa), default=0)
        if not vagas_da_faixa:
            continue
        antes = FOLGA + (TOPO_DA_FRONTEIRA if em_linha else 0) if faixa else 0
        inicio[faixa] = cursor + antes
        cursor = inicio[faixa] + vagas_da_faixa * (tamanho + vao) - vao
        cursor += (FOLGA if faixa else 0) + ENTRE_FAIXAS
    # O eixo das camadas começa depois da folga e do título de uma caixa de fronteira.
    comeco = MARGEM + FOLGA + TOPO_DA_FRONTEIRA
    posicao: dict[str, tuple[int, int]] = {}
    for i in ids:
        faixa, vaga = lugar[i]
        ao_longo = comeco + camada[i] * passo_camada
        atravessado = inicio[faixa] + vaga * (tamanho + vao)
        posicao[i] = (ao_longo, atravessado) if em_linha else (atravessado, ao_longo)
    caixas: dict[str, Caixa] = {}
    for f in fronteiras:
        xs = [posicao[m][0] for m in f.membros]
        ys = [posicao[m][1] for m in f.membros]
        x0, y0 = min(xs) - FOLGA, min(ys) - FOLGA - TOPO_DA_FRONTEIRA
        caixas[f.id] = (x0, y0, max(xs) + w + FOLGA - x0, max(ys) + h + FOLGA - y0)
    return posicao, caixas


ESTILO_DA_FRONTEIRA = (
    "rounded=0;whiteSpace=wrap;html=1;dashed=1;fillColor=none;verticalAlign=top;align=left;"
    "spacingLeft=8;fontStyle=1;container=1;collapsible=0;"
)


def _com_fronteiras(
    folha: _Folha,
    ids: list[str],
    arestas: list[tuple[str, str]],
    fronteiras: list[Fronteira],
    em_linha: bool,
    tamanho: tuple[int, int],
    desenhar: Callable[[str, int, int, int, int, str], None],
) -> None:
    """Põe as fronteiras e os nós na folha. Um nó dentro de uma fronteira é filho dela, com a
    posição relativa à caixa, e anda junto quando a caixa anda no draw.io."""
    w, h = tamanho
    posicao, caixas = _distribuir(ids, arestas, fronteiras, em_linha, w, h)
    dono = {m: f.id for f in fronteiras for m in f.membros}
    for f in fronteiras:
        folha.vertice(
            f"f-{f.id}", html.escape(f.rotulo, quote=False), ESTILO_DA_FRONTEIRA, *caixas[f.id]
        )
    for i in ids:
        x, y = posicao[i]
        if i in dono:
            x0, y0, _, _ = caixas[dono[i]]
            desenhar(i, x - x0, y - y0, w, h, f"f-{dono[i]}")
        else:
            desenhar(i, x, y, w, h, "1")


ESTILOS_DO_FLUXO: dict[Forma, str] = {
    "processo": "rounded=1;whiteSpace=wrap;html=1;arcSize=8;",
    "decisao": "rhombus;whiteSpace=wrap;html=1;",
    "banco": "shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;size=12;",
    "fila": "shape=process;whiteSpace=wrap;html=1;backgroundOutline=1;",
    "inicio_fim": "rounded=1;whiteSpace=wrap;html=1;arcSize=50;",
    "externo": "rounded=0;whiteSpace=wrap;html=1;dashed=1;",
}
LIGACAO = "edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;endArrow=block;endFill=1;"
LIGACAO_ASSINCRONA = (
    "edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;dashed=1;endArrow=open;endFill=0;"
)
RELACAO_C4 = "edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;dashed=1;endArrow=block;endFill=1;"


def _de_volta(arestas: list[tuple[str, str]], ids: list[str], em_linha: bool) -> list[str]:
    """O estilo extra de cada aresta: a que volta para uma camada anterior sai e entra por cima
    (ou pela esquerda, de cima para baixo), em vez de atravessar os nós do caminho."""
    camada = _camadas(ids, arestas)
    volta = (
        "exitX=0.5;exitY=0;entryX=0.5;entryY=0;"
        if em_linha
        else "exitX=0;exitY=0.5;entryX=0;entryY=0.5;"
    )
    return [volta if camada[para] <= camada[de] else "" for de, para in arestas]


def _drawio_fluxo(d: Fluxo) -> str:
    folha = _Folha()
    por_id = {n.id: n for n in d.nos}

    def desenhar(i: str, x: int, y: int, w: int, h: int, pai: str) -> None:
        no = por_id[i]
        folha.vertice(f"n-{i}", _html(no.rotulo), ESTILOS_DO_FLUXO[no.forma], x, y, w, h, pai)

    arestas = [(lig.de, lig.para) for lig in d.ligacoes]
    em_linha = d.direcao == "LR"
    _com_fronteiras(folha, list(por_id), arestas, d.fronteiras, em_linha, (160, 70), desenhar)
    voltas = _de_volta(arestas, list(por_id), em_linha)
    for n, (lig, volta) in enumerate(zip(d.ligacoes, voltas, strict=True), 1):
        estilo = (LIGACAO_ASSINCRONA if lig.assincrona else LIGACAO) + volta
        folha.aresta(f"l-{n}", _html(lig.rotulo or ""), estilo, f"n-{lig.de}", f"n-{lig.para}")
    return folha.xml(d.titulo)


ESTILOS_DO_C4: dict[TipoC4, tuple[str, str]] = {
    "pessoa": ("Pessoa", "rounded=1;arcSize=30;fillColor=#08427B;strokeColor=#073B6F;"),
    "sistema": ("Sistema", "rounded=1;arcSize=8;fillColor=#1168BD;strokeColor=#0B4884;"),
    "sistema_externo": (
        "Sistema externo",
        "rounded=1;arcSize=8;fillColor=#999999;strokeColor=#8A8A8A;",
    ),
    "conteiner": ("Contêiner", "rounded=1;arcSize=8;fillColor=#438DD5;strokeColor=#3C7FC0;"),
    "banco": (
        "Banco",
        "shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=12;fillColor=#438DD5;strokeColor=#3C7FC0;",
    ),
    "fila": ("Fila", "shape=process;backgroundOutline=1;fillColor=#438DD5;strokeColor=#3C7FC0;"),
}


def _drawio_c4(d: C4) -> str:
    folha = _Folha()
    por_id = {e.id: e for e in d.elementos}

    def desenhar(i: str, x: int, y: int, w: int, h: int, pai: str) -> None:
        e = por_id[i]
        nome, estilo = ESTILOS_DO_C4[e.tipo]
        tipo = (
            f"[{nome}: {e.tecnologia}]"
            if e.tecnologia and e.tipo in COM_TECNOLOGIA
            else f"[{nome}]"
        )
        valor = f"<b>{html.escape(e.rotulo, quote=False)}</b><br>{_html(tipo, e.descricao or '')}"
        folha.vertice(
            f"e-{i}", valor, f"{estilo}whiteSpace=wrap;html=1;fontColor=#ffffff;", x, y, w, h, pai
        )

    arestas = [(r.de, r.para) for r in d.relacoes]
    _com_fronteiras(folha, list(por_id), arestas, d.fronteiras, True, (220, 110), desenhar)
    voltas = _de_volta(arestas, list(por_id), True)
    for n, (r, volta) in enumerate(zip(d.relacoes, voltas, strict=True), 1):
        rotulo = _html(r.rotulo, f"[{r.tecnologia}]" if r.tecnologia else "")
        folha.aresta(f"r-{n}", rotulo, RELACAO_C4 + volta, f"e-{r.de}", f"e-{r.para}")
    return folha.xml(d.titulo)


ESTILOS_DA_MENSAGEM = {
    "sincrona": "html=1;verticalAlign=bottom;endArrow=block;endFill=1;",
    "resposta": "html=1;verticalAlign=bottom;dashed=1;endArrow=open;endFill=0;",
    "assincrona": "html=1;verticalAlign=bottom;endArrow=open;endFill=0;",
}
LARGURA_DO_PARTICIPANTE = 160
ENTRE_PARTICIPANTES = 60
CABECA = 50
LINHA = 44


def _drawio_sequencia(d: Sequencia) -> str:
    folha = _Folha()
    passo_x = LARGURA_DO_PARTICIPANTE + ENTRE_PARTICIPANTES
    centro = {
        p.id: MARGEM + n * passo_x + LARGURA_DO_PARTICIPANTE // 2
        for n, p in enumerate(d.participantes)
    }
    quadros: list[tuple[str, int, int, int, int]] = []
    y = MARGEM + CABECA + 40
    numero = 0

    def mensagem(m: Mensagem) -> None:
        nonlocal y, numero
        numero += 1
        valor = _html(f"{numero}. {m.texto}")
        estilo = ESTILOS_DA_MENSAGEM[m.seta]
        if m.de == m.para:
            x = centro[m.de]
            folha.aresta(
                f"m-{numero}",
                valor,
                estilo,
                pontas=((x, y), (x, y + 20)),
                pelo_caminho=[(x + 50, y), (x + 50, y + 20)],
            )
            y += 20
        else:
            folha.aresta(
                f"m-{numero}", valor, estilo, pontas=((centro[m.de], y), (centro[m.para], y))
            )
        y += LINHA

    for passo in d.passos:
        if isinstance(passo, Mensagem):
            mensagem(passo)
            continue
        envolvidos = [centro[p] for m in _mensagens([passo]) for p in (m.de, m.para)]
        x0, x1 = min(envolvidos) - 90, max(envolvidos) + 90
        topo = y - 20
        for n, ramo in enumerate(passo.ramos):
            if n:
                folha.aresta(
                    f"s-{len(folha.celulas)}",
                    "",
                    "html=1;endArrow=none;dashed=1;",
                    pontas=((x0, y - 20), (x1, y - 20)),
                )
            folha.vertice(
                f"c-{len(folha.celulas)}",
                _html(f"[{ramo.condicao}]"),
                "text;html=1;align=left;verticalAlign=middle;",
                x0 + 70,
                y - 18,
                max(x1 - x0 - 80, 80),
                24,
            )
            y += 24
            for m in ramo.mensagens:
                mensagem(m)
        quadros.append((passo.operador, x0, topo, x1 - x0, y - topo - 14))
        y += 10
    altura = y - MARGEM
    vida = (
        "shape=umlLifeline;perimeter=lifelinePerimeter;html=1;container=1;collapsible=0;"
        f"recursiveResize=0;outlineConnect=0;size={CABECA};"
    )
    for p in d.participantes:
        # O ator é o boneco estreito, com o nome embaixo; o sistema é a caixa larga.
        w = 40 if p.ator else LARGURA_DO_PARTICIPANTE
        estilo = (
            "participant=umlActor;verticalAlign=top;spacingTop=52;whiteSpace=nowrap;"
            if p.ator
            else "whiteSpace=wrap;"
        )
        folha.vertice(
            f"p-{p.id}", _html(p.rotulo), vida + estilo, centro[p.id] - w // 2, MARGEM, w, altura
        )
    for n, (operador, x, topo, w, h) in enumerate(quadros, 1):
        estilo = "shape=umlFrame;whiteSpace=wrap;html=1;width=60;height=24;fillColor=none;"
        folha.vertice(f"b-{n}", operador, estilo, x, topo, w, h)
    # As linhas de vida e os quadros vão para o fundo: as mensagens ficam por cima.
    fundo = [c for c in folha.celulas if c.get("id", "")[:2] in ("p-", "b-")]
    folha.celulas = fundo + [c for c in folha.celulas if c not in fundo]
    return folha.xml(d.titulo)


def para_drawio(d: Fluxo | C4 | Sequencia) -> str:
    match d:
        case Fluxo():
            return _drawio_fluxo(d)
        case C4():
            return _drawio_c4(d)
        case Sequencia():
            return _drawio_sequencia(d)
