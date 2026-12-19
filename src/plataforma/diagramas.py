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
import math
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Callable
from typing import Annotated, Literal, NamedTuple, TypeAlias

from pydantic import Field, model_validator

from plataforma.textos import Formato as _Formato
from plataforma.textos import linha as _linha
from plataforma.textos import opcional as _opcional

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

# O rótulo vem do LLM, que lê o Jira e o Confluence. O Mermaid lê %%{init: ...}%% em qualquer
# ponto do texto como diretiva, que muda a configuração e o CSS do desenho: o % nunca sai cru.
# No fluxo e no C4, as entidades #nome; não funcionam dentro das aspas, e o caractere vira o
# parecido de largura total. Na sequência, # e ; quebram o texto, e as entidades funcionam.
NO_ROTULO = str.maketrans({'"': "'", "<": "＜", ">": "＞", "%": "％"})
ENTIDADE = re.compile(r"#(\w+);")
DA_SEQUENCIA = re.compile(r"[#;%]")


def _rotulo(texto: str) -> str:
    """Um texto entre aspas no fluxo ou no C4."""
    return ENTIDADE.sub(r"＃\1;", texto.translate(NO_ROTULO))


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
FAIXA_MINIMA_DO_TITULO = 30
LINHA_DO_TITULO = 15
MARGEM_DO_TEXTO = 2
RECUO_DO_TITULO = 8
ENTRE_FAIXAS = 40
# Entre duas linhas paralelas no mesmo vão ou corredor.
ENTRE_TRILHOS = 10
# Entre duas portas no mesmo lado, e a menor distância de uma porta até a quina.
ENTRE_PORTAS = 20
PONTA_DO_LADO = 10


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
Ponto: TypeAlias = tuple[int, int]

# O roteamento trabalha em dois eixos: "a" segue as camadas (x no LR, y no TB) e "b" as cruza.
# Os nós ficam numa grade, com a camada no eixo a e a linha no eixo b (uma linha por vaga de
# cada faixa). Entre duas camadas há um vão; entre duas linhas, um corredor. Nenhum nó fica num
# vão nem num corredor: a linha que corre por eles não atravessa caixa nenhuma. Uma ligação sai
# e entra por um dos lados da caixa: "fim" e "inicio" olham a camada seguinte e a anterior;
# "antes" e "depois" olham a linha de cima e a de baixo (no TB, a da esquerda e a da direita).
Lado = Literal["fim", "inicio", "antes", "depois"]
Pista: TypeAlias = tuple[Literal["a", "b"], int]


class _Plano(NamedTuple):
    """O caminho de uma ligação na grade, antes das coordenadas: o lado por onde sai, o lado
    por onde entra e as pistas por onde corre, na ordem. A pista ("a", c) é o vão entre as
    camadas c e c+1; ("b", k) é o corredor logo acima da linha k, e o de número igual ao total
    de linhas fica abaixo de todas."""

    saida: Lado
    entrada: Lado
    pistas: tuple[Pista, ...]


class _Rota(NamedTuple):
    """A linha de uma ligação no draw.io: o trecho do estilo que fixa as portas de saída e de
    entrada, e os pontos do caminho. A linha liga porta, pontos e porta em reta, e cada trecho
    é horizontal ou vertical."""

    portas: str
    pontos: tuple[Ponto, ...]


def _plano(cs: int, ct: int, rs: int, rt: int) -> _Plano:
    """A ligação para a camada seguinte sai pela frente, sobe ou desce no vão e entra por trás.
    As outras (as que pulam camadas, as que voltam e os laços) saem pelo lado que olha a linha
    do destino, correm no corredor colado à origem e, se o corredor do destino for outro, trocam
    de corredor no vão logo antes da ponta mais funda. Assim a linha não sobe além da camada de
    cima das pontas nem atravessa o título de uma fronteira que abre depois desse vão."""
    if ct == cs + 1:
        return _Plano("fim", "inicio", () if rs == rt else (("a", cs),))
    saida: Lado = "depois" if rt > rs else "antes"
    entrada: Lado = "depois" if rs > rt else "antes"
    ks, kt = rs + (saida == "depois"), rt + (entrada == "depois")
    if ks == kt:
        return _Plano(saida, entrada, (("b", ks),))
    return _Plano(
        saida, entrada, (("b", ks), ("a", max(cs, ct) - 1 if ct != cs else ct), ("b", kt))
    )


def _defronte(lado: Lado, camada: int, linha: int) -> tuple[str, int, int]:
    """Os dois lados que se olham através de um vão, ou de um corredor, dividem as posições das
    portas: duas ligações diferentes nunca correm na mesma altura junto de um vão."""
    match lado:
        case "fim":
            return ("a", camada, linha)
        case "inicio":
            return ("a", camada - 1, linha)
        case "antes":
            return ("b", linha, camada)
        case "depois":
            return ("b", linha + 1, camada)


def _espalhar(quantas: int, comprimento: int) -> list[int]:
    """Os desvios do meio do lado para `quantas` portas, ENTRE_PORTAS uma da outra, ou mais
    juntas quando o lado não comporta, sem chegar a PONTA_DO_LADO da quina."""
    if quantas == 1:
        return [0]
    passo = max(1, min(ENTRE_PORTAS, (comprimento - 2 * PONTA_DO_LADO) // (quantas - 1)))
    primeiro = -(passo * (quantas - 1)) // 2
    return [primeiro + n * passo for n in range(quantas)]


def _ordem_na_pista(pontas: list[tuple[int, int]]) -> tuple[int, ...]:
    """A chave que ordena os trilhos de uma pista para cruzar menos linhas. Cada ponta é a
    posição ao longo da pista e o lado de onde a linha chega (-1, o de coordenada menor; +1, o
    outro). Em U, a mais larga corre por fora; em Z, a ordem que evita cruzar as vizinhas."""
    (p, lado_p), (q, lado_q) = pontas
    if lado_p == lado_q:
        return (0, abs(p - q)) if lado_p < 0 else (2, -abs(p - q))
    menor, maior = (p, q) if lado_p < 0 else (q, p)
    return (1, maior < menor, menor if maior < menor else -menor)


def _largura_do_titulo(texto: str) -> float:
    """A largura do texto na fonte do título (Helvetica em negrito, 12 px), arredondada para
    cima por classe de letra: o arquivo não sabe com que fonte o draw.io vai desenhar."""

    def letra(c: str) -> float:
        if c in "MWmw@%" or unicodedata.east_asian_width(c) in "WF":
            return 1.0
        if c in " !'(),-./:;I[]fijlt|":
            return 0.34
        return 0.78 if c.isupper() or c in "&+<=>~" else 0.62

    sem_acento = unicodedata.normalize("NFKD", texto)
    return 12 * sum(letra(c) for c in sem_acento if not unicodedata.combining(c))


def _faixa_do_titulo(rotulo: str, comprimento: int, em_linha: bool) -> int:
    """A altura da faixa do título, que quebra por palavra no comprimento da caixa. O draw.io
    desconta dele a margem do texto: 2 px no título girado do LR, 10 no do TB."""
    cabe = comprimento - MARGEM_DO_TEXTO - (0 if em_linha else RECUO_DO_TITULO)
    linhas, ocupado = 1, 0.0
    for palavra in rotulo.replace("-", "- ").split():
        largura = _largura_do_titulo(palavra)
        com_espaco = ocupado + _largura_do_titulo(" ") + largura if ocupado else largura
        if ocupado and com_espaco > cabe:
            linhas, ocupado = linhas + 1, largura
        else:
            ocupado = com_espaco
    return max(FAIXA_MINIMA_DO_TITULO, LINHA_DO_TITULO * linhas)


def _recuo(estilo: str, lado: int, fundo: int, desvio: int) -> int:
    """Quanto a porta entra na caixa para cair no contorno da forma, e não no retângulo: o
    losango estreita até a ponta e o canto arredondado curva. `lado` é o comprimento do lado da
    porta; `fundo`, o da caixa na direção em que a linha sai."""
    d = abs(desvio)
    if estilo.startswith("rhombus"):
        return round(d * fundo / lado)
    if "rounded=1" not in estilo:
        return 0
    arco = re.search(r"arcSize=(\d+)", estilo)
    raio = min(lado, fundo) * (int(arco.group(1)) if arco else 15) / 100
    alem = min(d - (lado / 2 - raio), raio)
    return round(raio - math.sqrt(raio * raio - alem * alem)) if alem > 0 else 0


# Para cada lado: a fração da caixa no meio do lado, nos eixos a e b, e o sinal do recuo.
LADOS: dict[Lado, tuple[float, float, int]] = {
    "fim": (1, 0.5, -1),
    "inicio": (0, 0.5, 1),
    "antes": (0.5, 0, 1),
    "depois": (0.5, 1, -1),
}


def _porta(papel: str, lado: Lado, desvio: int, recuo: int, em_linha: bool) -> str:
    """O trecho do estilo que fixa a porta: o draw.io põe a linha em x + w*exitX + exitDx e
    y + h*exitY + exitDy, sem levar o ponto para o perímetro."""
    fa, fb, sinal = LADOS[lado]
    da, db = (sinal * recuo, desvio) if lado in ("fim", "inicio") else (desvio, sinal * recuo)
    fx, fy, dx, dy = (fa, fb, da, db) if em_linha else (fb, fa, db, da)
    return f"{papel}X={fx:g};{papel}Y={fy:g};{papel}Dx={dx};{papel}Dy={dy};{papel}Perimeter=0;"


def _distribuir(
    ids: list[str],
    arestas: list[tuple[str, str]],
    fronteiras: list[Fronteira],
    em_linha: bool,
    w: int,
    h: int,
    estilos: dict[str, str],
) -> tuple[dict[str, tuple[int, int]], dict[str, Caixa], list[_Rota]]:
    """A posição de cada nó, a caixa de cada fronteira e a rota de cada ligação. As camadas
    seguem o sentido das ligações; cada fronteira ocupa uma faixa própria no outro eixo, para
    que nenhuma caixa cubra um nó de fora. Cada ligação ganha um trilho só dela em cada pista
    por onde passa; o vão ou o corredor só cresce quando os trilhos não cabem nele."""
    camada = _camadas(ids, arestas)
    faixa_de = {m: n + 1 for n, f in enumerate(fronteiras) for m in f.membros}
    vagas: dict[tuple[int, int], int] = {}
    lugar: dict[str, tuple[int, int]] = {}
    for i in ids:
        chave = (faixa_de.get(i, 0), camada[i])
        lugar[i] = (chave[0], vagas.get(chave, 0))
        vagas[chave] = lugar[i][1] + 1
    linhas = sorted(set(lugar.values()))
    linha = {i: linhas.index(lugar[i]) for i in ids}
    comp_a, comp_b = (w, h) if em_linha else (h, w)
    planos = [_plano(camada[de], camada[para], linha[de], linha[para]) for de, para in arestas]
    na_pista: dict[Pista, list[int]] = {}
    for n, plano in enumerate(planos):
        for pista in plano.pistas:
            na_pista.setdefault(pista, []).append(n)

    def livre(base: int, pista: Pista) -> int:
        trilhos = len(na_pista.get(pista, []))
        return max(base, ENTRE_TRILHOS * (trilhos + 1)) if trilhos else base

    # Onde correm os trilhos de cada pista: o começo e a largura da parte livre, fora da folga
    # e do título das fronteiras. O título fica no começo do eixo a: em cima no TB, à esquerda
    # no LR. O título da fronteira que abre depois de um vão fica antes dos trilhos desse vão: a
    # caixa avança até ele, e a linha que entra pelo vão passa depois do título.
    faixa_livre: dict[Pista, tuple[int, int]] = {}
    inicio_b: list[int] = []
    b = 0
    anterior: int | None = None
    for k, (faixa, _) in enumerate(linhas):
        if faixa == anterior:
            perto, base, longe = 0, (40 if em_linha else 50), 0
        else:
            perto = FOLGA if anterior else 0
            base = ENTRE_FAIXAS if k else MARGEM
            longe = FOLGA if faixa else 0
        largura = livre(base, ("b", k))
        faixa_livre[("b", k)] = (b + perto, largura)
        inicio_b.append(b + perto + largura + longe)
        b = inicio_b[-1] + comp_b
        anterior = faixa
    b += FOLGA if anterior else 0
    faixa_livre[("b", len(linhas))] = (b, livre(0, ("b", len(linhas))))
    extensao_b: dict[str, tuple[int, int]] = {}
    faixa_da_camada: dict[int, int] = {}
    for f in fronteiras:
        bs = [inicio_b[linha[m]] for m in f.membros]
        b0, b1 = min(bs) - FOLGA, max(bs) + comp_b + FOLGA
        extensao_b[f.id] = (b0, b1)
        primeira = min(camada[m] for m in f.membros)
        faixa_do_titulo = _faixa_do_titulo(f.rotulo, b1 - b0, em_linha)
        faixa_da_camada[primeira] = max(faixa_da_camada.get(primeira, 0), faixa_do_titulo)
    fecham = {max(camada[m] for m in f.membros) for f in fronteiras}
    inicio_a = [MARGEM + FOLGA + faixa_da_camada.get(0, FAIXA_MINIMA_DO_TITULO)]
    for c in range(max(camada.values())):
        perto = FOLGA if c in fecham else 0
        titulo, longe = (faixa_da_camada[c + 1], FOLGA) if c + 1 in faixa_da_camada else (0, 0)
        excesso = max(0, titulo - FAIXA_MINIMA_DO_TITULO)
        vao = (140 if em_linha else 90) + excesso
        largura = livre(vao - perto - titulo - longe, ("a", c))
        faixa_livre[("a", c)] = (inicio_a[c] + comp_a + perto + titulo, largura)
        inicio_a.append(inicio_a[c] + comp_a + perto + titulo + largura + longe)

    posicao: dict[str, tuple[int, int]] = {}
    for i in ids:
        pa, pb = inicio_a[camada[i]], inicio_b[linha[i]]
        posicao[i] = (pa, pb) if em_linha else (pb, pa)
    caixas: dict[str, Caixa] = {}
    for f in fronteiras:
        primeira = min(camada[m] for m in f.membros)
        a0 = (
            faixa_livre[("a", primeira - 1)][0] if primeira else inicio_a[primeira] - FOLGA
        ) - faixa_da_camada[primeira]
        a1 = inicio_a[max(camada[m] for m in f.membros)] + comp_a + FOLGA
        b0, b1 = extensao_b[f.id]
        x0, y0, x1, y1 = (a0, b0, a1, b1) if em_linha else (b0, a0, b1, a1)
        caixas[f.id] = (x0, y0, x1 - x0, y1 - y0)

    # As portas. Uma ponta é (ligação, "s") para a saída e (ligação, "t") para a entrada. A
    # ligação reta entre vizinhas na mesma linha usa a mesma vaga dos dois lados do vão.
    ordem_das_vagas: dict[tuple[str, int, int], dict[tuple[int, str], tuple[int, int, str]]] = {}
    vaga_da_ponta: dict[tuple[int, str], tuple[tuple[str, int, int], tuple[int, str]]] = {}
    for n, ((de, para), plano) in enumerate(zip(arestas, planos, strict=True)):
        for papel, no, outro, lado in (
            ("s", de, para, plano.saida),
            ("t", para, de, plano.entrada),
        ):
            par = _defronte(lado, camada[no], linha[no])
            if par[0] == "a":
                vaga = (n, "s") if linha[de] == linha[para] else (n, papel)
                chave = (linha[outro], n, "")
            else:
                rumo = 2 * plano.pistas[1][1] + 1 if len(plano.pistas) == 3 else 2 * camada[outro]
                vaga, chave = (n, papel), (rumo, n, papel)
            ordem_das_vagas.setdefault(par, {})[vaga] = chave
            vaga_da_ponta[(n, papel)] = (par, vaga)
    desvio_da_vaga = {}
    for par, chaves in ordem_das_vagas.items():
        ordem = sorted(chaves, key=chaves.__getitem__)
        comprimento = comp_b if par[0] == "a" else comp_a
        desvios = _espalhar(len(ordem), comprimento)
        # A primeira ligação reta do par vai para o meio do lado, se as outras ainda cabem.
        meio = next((d for v, d in zip(ordem, desvios, strict=True) if not planos[v[0]].pistas), 0)
        if max(abs(d - meio) for d in desvios) <= comprimento // 2 - PONTA_DO_LADO:
            desvios = [d - meio for d in desvios]
        for vaga, d in zip(ordem, desvios, strict=True):
            desvio_da_vaga[(par, vaga)] = d

    def ponta(n: int, papel: str) -> tuple[str, Lado, int, int]:
        """O nó, o lado, o desvio e a posição da porta ao longo do lado (no eixo b para os lados
        fim e inicio, no eixo a para antes e depois)."""
        no = arestas[n][0 if papel == "s" else 1]
        lado = planos[n].saida if papel == "s" else planos[n].entrada
        d = desvio_da_vaga[vaga_da_ponta[(n, papel)]]
        if lado in ("fim", "inicio"):
            return no, lado, d, inicio_b[linha[no]] + comp_b // 2 + d
        return no, lado, d, inicio_a[camada[no]] + comp_a // 2 + d

    def no_corredor(n: int, papel: str) -> tuple[int, int]:
        _, lado, _, posicao_da_porta = ponta(n, papel)
        return posicao_da_porta, -1 if lado == "depois" else 1

    # Os trilhos: primeiro os corredores (a troca de corredor conta no meio do vão), depois os
    # vãos, que já sabem a altura dos trilhos nos corredores.
    trilho: dict[tuple[Pista, int], int] = {}

    def assentar(pista: Pista, pontas: dict[int, list[tuple[int, int]]]) -> None:
        comeco, largura = faixa_livre[pista]
        ordem = sorted(pontas, key=lambda n: (_ordem_na_pista(pontas[n]), n))
        for posto, n in enumerate(ordem, 1):
            trilho[(pista, n)] = comeco + largura * posto // (len(ordem) + 1)

    for pista, quais in na_pista.items():
        if pista[0] != "b":
            continue
        pontas = {}
        for n in quais:
            plano = planos[n]
            if len(plano.pistas) == 1:
                pontas[n] = [no_corredor(n, "s"), no_corredor(n, "t")]
                continue
            comeco, largura = faixa_livre[plano.pistas[1]]
            meio, ks, kt = comeco + largura // 2, plano.pistas[0][1], plano.pistas[2][1]
            pontas[n] = (
                [no_corredor(n, "s"), (meio, 1 if kt > ks else -1)]
                if pista == plano.pistas[0]
                else [(meio, -1 if ks < kt else 1), no_corredor(n, "t")]
            )
        assentar(pista, pontas)
    for pista, quais in na_pista.items():
        if pista[0] != "a":
            continue
        pontas = {}
        for n in quais:
            plano = planos[n]
            if len(plano.pistas) == 1:
                pontas[n] = [(ponta(n, "s")[3], -1), (ponta(n, "t")[3], 1)]
                continue
            frente = 1 if camada[arestas[n][1]] > camada[arestas[n][0]] else -1
            pontas[n] = [
                (trilho[(plano.pistas[0], n)], -frente),
                (trilho[(plano.pistas[2], n)], frente),
            ]
        assentar(pista, pontas)

    rotas: list[_Rota] = []
    for n, plano in enumerate(planos):
        saida, entrada = ponta(n, "s"), ponta(n, "t")
        portas = ""
        for papel, (no, lado, d, _) in (("exit", saida), ("entry", entrada)):
            lado_da_porta, fundo = (
                (comp_b, comp_a) if lado in ("fim", "inicio") else (comp_a, comp_b)
            )
            portas += _porta(papel, lado, d, _recuo(estilos[no], lado_da_porta, fundo, d), em_linha)
        s, t = saida[3], entrada[3]
        match [trilho[(pista, n)] for pista in plano.pistas]:
            case []:
                pontos = []
            case [vao] if plano.pistas[0][0] == "a":
                pontos = [(vao, s), (vao, t)]
            case [corredor]:
                pontos = [(s, corredor), (t, corredor)]
            case [k1, vao, k2]:
                pontos = [(s, k1), (vao, k1), (vao, k2), (t, k2)]
        rotas.append(_Rota(portas, tuple(p if em_linha else (p[1], p[0]) for p in pontos)))
    return posicao, caixas, rotas


ESTILO_DA_FRONTEIRA = (
    "rounded=0;whiteSpace=wrap;html=1;dashed=1;fillColor=none;verticalAlign=top;{titulo}"
    "fontStyle=1;container=1;collapsible=0;"
)
# O título fica no começo do eixo a. No TB, em cima, alinhado à esquerda. No LR, à esquerda: o
# texto gira (horizontal=0) e se centra na altura da caixa.
TITULO_DA_FRONTEIRA = {
    False: f"align=left;spacingLeft={RECUO_DO_TITULO};",
    True: "horizontal=0;align=center;",
}


def _com_fronteiras(
    folha: _Folha,
    ids: list[str],
    arestas: list[tuple[str, str]],
    fronteiras: list[Fronteira],
    em_linha: bool,
    tamanho: tuple[int, int],
    estilos: dict[str, str],
    desenhar: Callable[[str, int, int, int, int, str], None],
) -> list[_Rota]:
    """Põe as fronteiras e os nós na folha e devolve a rota de cada ligação. Um nó dentro de
    uma fronteira é filho dela, com a posição relativa à caixa, e anda junto quando a caixa anda
    no draw.io."""
    w, h = tamanho
    posicao, caixas, rotas = _distribuir(ids, arestas, fronteiras, em_linha, w, h, estilos)
    dono = {m: f.id for f in fronteiras for m in f.membros}
    for f in fronteiras:
        folha.vertice(
            f"f-{f.id}",
            html.escape(f.rotulo, quote=False),
            ESTILO_DA_FRONTEIRA.format(titulo=TITULO_DA_FRONTEIRA[em_linha]),
            *caixas[f.id],
        )
    for i in ids:
        x, y = posicao[i]
        if i in dono:
            x0, y0, _, _ = caixas[dono[i]]
            desenhar(i, x - x0, y - y0, w, h, f"f-{dono[i]}")
        else:
            desenhar(i, x, y, w, h, "1")
    return rotas


ESTILOS_DO_FLUXO: dict[Forma, str] = {
    "processo": "rounded=1;whiteSpace=wrap;html=1;arcSize=8;",
    "decisao": "rhombus;whiteSpace=wrap;html=1;",
    "banco": "shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;size=12;",
    "fila": "shape=process;whiteSpace=wrap;html=1;backgroundOutline=1;",
    "inicio_fim": "rounded=1;whiteSpace=wrap;html=1;arcSize=50;",
    "externo": "rounded=0;whiteSpace=wrap;html=1;dashed=1;",
}
# Sem edgeStyle, o draw.io liga porta, pontos e porta em reta: a linha desenhada é a da rota.
LIGACAO = "rounded=0;html=1;endArrow=block;endFill=1;"
LIGACAO_ASSINCRONA = "rounded=0;html=1;dashed=1;endArrow=open;endFill=0;"
RELACAO_C4 = "rounded=0;html=1;dashed=1;endArrow=block;endFill=1;"


def _drawio_fluxo(d: Fluxo) -> str:
    folha = _Folha()
    por_id = {n.id: n for n in d.nos}
    estilos = {n.id: ESTILOS_DO_FLUXO[n.forma] for n in d.nos}

    def desenhar(i: str, x: int, y: int, w: int, h: int, pai: str) -> None:
        folha.vertice(f"n-{i}", _html(por_id[i].rotulo), estilos[i], x, y, w, h, pai)

    arestas = [(lig.de, lig.para) for lig in d.ligacoes]
    rotas = _com_fronteiras(
        folha, list(por_id), arestas, d.fronteiras, d.direcao == "LR", (160, 70), estilos, desenhar
    )
    for n, (lig, rota) in enumerate(zip(d.ligacoes, rotas, strict=True), 1):
        estilo = (LIGACAO_ASSINCRONA if lig.assincrona else LIGACAO) + rota.portas
        folha.aresta(
            f"l-{n}",
            _html(lig.rotulo or ""),
            estilo,
            f"n-{lig.de}",
            f"n-{lig.para}",
            pelo_caminho=rota.pontos,
        )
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
    estilos = {
        e.id: f"{ESTILOS_DO_C4[e.tipo][1]}whiteSpace=wrap;html=1;fontColor=#ffffff;"
        for e in d.elementos
    }

    def desenhar(i: str, x: int, y: int, w: int, h: int, pai: str) -> None:
        e = por_id[i]
        nome = ESTILOS_DO_C4[e.tipo][0]
        tipo = (
            f"[{nome}: {e.tecnologia}]"
            if e.tecnologia and e.tipo in COM_TECNOLOGIA
            else f"[{nome}]"
        )
        valor = f"<b>{html.escape(e.rotulo, quote=False)}</b><br>{_html(tipo, e.descricao or '')}"
        folha.vertice(f"e-{i}", valor, estilos[i], x, y, w, h, pai)

    arestas = [(r.de, r.para) for r in d.relacoes]
    rotas = _com_fronteiras(
        folha, list(por_id), arestas, d.fronteiras, True, (220, 110), estilos, desenhar
    )
    for n, (r, rota) in enumerate(zip(d.relacoes, rotas, strict=True), 1):
        rotulo = _html(r.rotulo, f"[{r.tecnologia}]" if r.tecnologia else "")
        folha.aresta(
            f"r-{n}",
            rotulo,
            RELACAO_C4 + rota.portas,
            f"e-{r.de}",
            f"e-{r.para}",
            pelo_caminho=rota.pontos,
        )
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
