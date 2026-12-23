"""Mede quantas contradições entre mandates o confronto das regras deixa passar.

Cada caso do casos.toml vira uma execução com os mandates dele já lidos, e passa pelo mesmo
confronto.confrontar da plataforma: o mesmo prompt, o detector de limites, a conferência dos
trechos e a chance de corrigir. O que se mede é o que chegaria ao arquiteto em "Regras que se
chocam".
- Com contradição: achou se um item cita as duas frases que se chocam, cada uma no mandate dela.
  Qualquer outro item é um item a mais.
- Sem contradição: qualquer item é falso alarme.
- Caso sem resposta do modelo não é acerto nem erro: fica fora das taxas, e o relatório diz quantos.

Formato dos dados: a saída é JSON Lines. A primeira linha diz o modelo e as impressões do prompt,
do detector e dos casos; cada outra é uma Medida. Rodar de novo com a mesma --saida só faz o que
falta, e recusa se algum deles mudou. O readme.md traz o uso."""

import argparse
import difflib
import functools
import hashlib
import json
import os
import sys
import threading
import tomllib
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, NamedTuple, get_args

from pydantic import BaseModel, ConfigDict

from plataforma import agente as agentes
from plataforma import confronto, limites
from plataforma.cadastros import Cadastro, Mandate, Workflow
from plataforma.citacoes import Citacao, normal
from plataforma.conexoes import NIVEIS_DO_CLAUDE, abrir_provedor
from plataforma.configuracoes import Gateway, Headless
from plataforma.conversas import FonteLida, Rastro
from plataforma.execucoes import Acompanhamento, Execucao, Registro, card_lido, comecar, nova
from plataforma.modelo import ponte_claude
from plataforma.modelo.headless import Headless as ProvedorHeadless
from plataforma.modelo.servidor_mcp import SO_O_HOST
from plataforma.modelo.tipos import Usage

CASOS = Path(__file__).with_name("casos.toml")
CHAVE = "CONFRONTO_CHAVE_DO_GATEWAY"
AGORA = datetime(2026, 1, 1, tzinfo=UTC)
CARD = "Revisar as regras da casa\nO time quer saber se as regras de arquitetura valem juntas."
PALAVRAS_EM_COMUM = 4
SEM_MODELO = "nenhum (só o código)"

Tipo = Literal["valor", "prazo", "papel", "condicao", "ordem", "excecao", "estado", "termo"]
TIPOS: tuple[Tipo, ...] = get_args(Tipo)
GRUPOS = {"Valor e prazo": TIPOS[:2], "Os outros seis": TIPOS[2:]}


class _Formato(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Par(_Formato):
    id: str
    tipo: Tipo
    categoria: str
    titulo_a: str
    a: str
    a_mais: str
    titulo_b: str
    b: str
    b_sem: str
    b_mais: str
    porque: str


class Casos(_Formato):
    ruido: list[Mandate]
    par: list[Par]


class Caso(NamedTuple):
    id: str
    tipo: Tipo
    mandates: list[Cadastro[Mandate]]
    choque: tuple[Citacao, Citacao] | None


class Item(_Formato):
    """Uma divergência que chegaria ao arquiteto."""

    por: Literal["código", "modelo"]
    esperado: bool
    texto: str
    caso: str | None
    trechos: list[Citacao]


class Medida(_Formato):
    caso: str
    vez: int
    tipo: Tipo
    contradicao: bool
    falha: str | None
    itens: list[Item] = []
    descartados: str | None = None
    tokens_entrada: int = 0
    tokens_saida: int = 0
    custo_usd: float | None = None

    @property
    def achou(self) -> bool:
        return any(i.esperado for i in self.itens)

    @property
    def a_mais(self) -> int:
        return sum(not i.esperado for i in self.itens)


# --- Os casos ----------------------------------------------------------------------------------


def _mandate(numero: int, conteudo: Mandate) -> Cadastro[Mandate]:
    codigo = f"MAN-{numero:02}"
    return Cadastro[Mandate](numero=numero, codigo=codigo, versao=1, em=AGORA, conteudo=conteudo)


def _caso(par: Par, ruido: list[Mandate], contradicao: bool) -> Caso:
    b = par.b if contradicao else par.b_sem
    regra_a = Mandate(titulo=par.titulo_a, categoria=par.categoria, texto=f"{par.a} {par.a_mais}")
    regra_b = Mandate(titulo=par.titulo_b, categoria=par.categoria, texto=f"{b} {par.b_mais}")
    # Os dois mandates do par ficam separados pelo ruído, em posições fixas.
    conteudos = [*ruido[:1], regra_a, *ruido[1:-1], regra_b, *ruido[-1:]]
    mandates = [_mandate(n, c) for n, c in enumerate(conteudos, 1)]
    choque = (
        Citacao(onde=mandates[1].codigo, trecho=par.a),
        Citacao(onde=mandates[-2].codigo, trecho=b),
    )
    sufixo = "com" if contradicao else "sem"
    return Caso(f"{par.id}-{sufixo}", par.tipo, mandates, choque if contradicao else None)


def ler_casos(arquivo: Path = CASOS) -> list[Caso]:
    dados = Casos.model_validate(tomllib.loads(arquivo.read_text(encoding="utf-8")))
    return [_caso(par, dados.ruido, com) for par in dados.par for com in (True, False)]


# --- Uma medida --------------------------------------------------------------------------------


def _mesma_frase(a: str, b: str) -> bool:
    """Se um trecho citado é da frase esperada: um contém o outro, ou os dois têm um pedaço
    comum de algumas palavras."""
    a, b = normal(a), normal(b)
    if a in b or b in a:
        return True
    x, y = a.split(), b.split()
    comum = difflib.SequenceMatcher(None, x, y, autojunk=False).find_longest_match()
    return comum.size >= PALAVRAS_EM_COMUM


def esperado(registro: Registro, caso: Caso) -> bool:
    return caso.choque is not None and all(
        any(t.onde == lado.onde and _mesma_frase(t.trecho, lado.trecho) for t in registro.trechos)
        for lado in caso.choque
    )


def _execucao(caso: Caso) -> Execucao:
    fase = {"nome": "Leitura", "agente": 1, "instrucao": "Leia.", "artefatos": [], "portao": None}
    conteudo = Workflow(nome="Medição", descricao="Medição do confronto.", fases=[fase])
    workflow = Cadastro[Workflow](numero=1, codigo="W1", versao=1, em=AGORA, conteudo=conteudo)
    ex = comecar(nova(1, workflow, "MED-1", "", "colado", AGORA), AGORA)
    ex = card_lido(ex, AGORA, CARD.splitlines()[0], CARD)
    lidos = [
        FonteLida(tipo="mandate", id=m.codigo, titulo=m.conteudo.titulo) for m in caso.mandates
    ]
    passo = ex.passos[0].model_copy(update={"rastro": Rastro(fontes=lidos)})
    return ex.model_copy(update={"passos": [passo]})


class SemArtefatos:
    def atuais(self, _origem: Any) -> list:
        return []

    da_origem = atuais


Acesso = Headless | Gateway
Abrir = Callable[[Acesso, Callable[[str], None]], Any]


class Modelo(NamedTuple):
    nome: str
    acesso: Acesso
    abrir: Abrir


def medir(caso: Caso, vez: int, modelo: Modelo) -> Medida:
    ambiente = agentes.Ambiente(
        skills=list,
        fontes=agentes.Fontes(mandates=lambda: caso.mandates, site=lambda: None),
        modelo=lambda: modelo.acesso,
        abrir=modelo.abrir,
        porta_mcp=SO_O_HOST.porta,
        artefatos=SemArtefatos(),
    )
    acompanhamento = Acompanhamento(_execucao(caso), lambda _ex: None)
    ex = confronto.confrontar(acompanhamento, ambiente)
    medida = functools.partial(
        Medida, caso=caso.id, vez=vez, tipo=caso.tipo, contradicao=caso.choque is not None
    )
    if ex.confronto is None or ex.confronto.passadas == 0:
        return medida(falha=ex.linha_do_tempo[-1].texto)
    uso = ex.passos[0].uso
    return medida(
        falha=None,
        itens=[
            Item(
                por="modelo" if r.limite is None else "código",
                esperado=esperado(r, caso),
                texto=r.texto,
                caso=r.caso,
                trechos=r.trechos,
            )
            for r in ex.registros
            if r.tipo == "divergencia"
        ],
        descartados=next((n for n in ex.confronto.notas if "descartado" in n), None),
        tokens_entrada=uso.tokens_entrada,
        tokens_saida=uso.tokens_saida,
        custo_usd=uso.custo_usd,
    )


# --- O modelo ----------------------------------------------------------------------------------


class _Calado:
    """Responde que não achou nada: sobra o que o código acha sozinho."""

    def responder_json(self, *_pedido: Any) -> tuple[confronto.Achados, Usage]:
        vazio = confronto.Achados(divergencias=[], limites=[], criticas=[])
        return vazio, Usage(input_tokens=0, output_tokens=0)


class _ClaudeLocal:
    """O transporte da ponte sem a ponte: o claude desta máquina, com os mesmos argumentos."""

    def __init__(self, claude: str):
        self._claude = [ponte_claude.achar_claude(claude)]

    def __call__(self, pedido: Any, cancelamento: Any = None) -> Iterator[ponte_claude.Evento]:
        cancelamento = cancelamento or ponte_claude.Cancelamento()
        relogio = threading.Timer(ponte_claude.PRAZO, cancelamento.cancelar, (ponte_claude.PRAZO,))
        relogio.daemon = True
        relogio.start()
        try:
            yield from ponte_claude.executar(
                self._claude, ponte_claude.raiz_padrao(), pedido, cancelamento
            )
        finally:
            relogio.cancel()

    def destino(self) -> str:
        return ponte_claude.versao_do_claude(self._claude)


def _sempre(provedor: Any) -> Abrir:
    @contextmanager
    def abrir(_acesso: Acesso, _ao_esperar: Callable[[str], None]) -> Iterator[Any]:
        yield provedor

    return abrir


# Só a mensagem de erro lê o acesso quando a plataforma não passa pela ponte.
SEM_PONTE = Headless(url_da_ponte="http://127.0.0.1:8765", token="sem-ponte")


def escolher_modelo(args: argparse.Namespace) -> Modelo:
    if args.sem_modelo:
        return Modelo(SEM_MODELO, SEM_PONTE, _sempre(_Calado()))
    if args.gateway is None:
        nome = args.modelo or NIVEIS_DO_CLAUDE["forte"]
        transporte = _ClaudeLocal(args.claude)
        provedor = ProvedorHeadless(transporte, {**NIVEIS_DO_CLAUDE, "forte": nome})
        return Modelo(f"{nome}, {transporte.destino()}", SEM_PONTE, _sempre(provedor))
    if not (chave := os.environ.get(CHAVE)):
        raise ValueError(f"defina a chave do gateway na variável de ambiente {CHAVE}")
    if not args.modelo:
        raise ValueError("diga em --modelo o nome que o gateway dá ao nível forte")
    modelos = dict.fromkeys(("rapido", "padrao", "forte"), args.modelo)
    acesso = Gateway(url=args.gateway, chave=chave, formato=args.formato, modelos=modelos)
    vez = threading.Lock()
    return Modelo(
        f"{args.modelo}, gateway {args.formato}",
        acesso,
        lambda acesso, ao_esperar: abrir_provedor(acesso, SO_O_HOST, vez, ao_esperar),
    )


# --- O relatório -------------------------------------------------------------------------------


def _taxa(parte: int, todo: int) -> str:
    return f"{parte}/{todo} ({100 * parte / todo:.0f}%)" if todo else "sem dado"


def _linha(nome: str, medidas: list[Medida]) -> str:
    com = [m for m in medidas if m.contradicao]
    sem = [m for m in medidas if not m.contradicao]
    achadas = [m for m in com if m.achou]
    colunas = (
        nome,
        _taxa(len(achadas), len(com)),
        _taxa(len(com) - len(achadas), len(com)),
        str(sum(any(i.esperado and i.por == "código" for i in m.itens) for m in achadas)),
        _taxa(sum(m.a_mais > 0 for m in sem), len(sem)),
        str(sum(m.a_mais for m in com)),
    )
    return f"| {' | '.join(colunas)} |"


def relatorio(modelo: str, medidas: list[Medida]) -> str:
    medidas = sorted(medidas, key=lambda m: (TIPOS.index(m.tipo), m.caso, m.vez))
    boas = [m for m in medidas if m.falha is None]
    linhas = [
        f"Modelo: {modelo}. Medidas: {len(boas)}.",
        "",
        "| Tipo | Achadas | Despercebidas | Achadas pelo código | Falsos alarmes | Itens a mais |",
        "| --- | --- | --- | --- | --- | --- |",
        *(_linha(t, por_tipo) for t in TIPOS if (por_tipo := [m for m in boas if m.tipo == t])),
        *(_linha(g, [m for m in boas if m.tipo in tipos]) for g, tipos in GRUPOS.items()),
        _linha("Total", boas),
    ]

    def lista(titulo: str, escolhidas: list[Medida]) -> None:
        if escolhidas:
            contagem = Counter(m.caso for m in escolhidas)
            linhas.append(f"\n{titulo}: {', '.join(f'{c} ({n}x)' for c, n in contagem.items())}.")

    lista("Passaram despercebidas", [m for m in boas if m.contradicao and not m.achou])
    lista("Falsos alarmes", [m for m in boas if not m.contradicao and m.a_mais])
    lista("Com achado descartado por trecho que não confere", [m for m in boas if m.descartados])
    if falhas := [m for m in medidas if m.falha is not None]:
        motivos = Counter(m.falha for m in falhas)
        linhas.append(f"\nSem resposta, fora das taxas: {len(falhas)}.")
        linhas += [f"- {n}x: {motivo}" for motivo, n in motivos.items()]
    if custos := [m.custo_usd for m in boas if m.custo_usd is not None]:
        linhas.append(f"\nCusto informado: US$ {sum(custos):.2f} em {len(custos)} medidas.")
    return "\n".join(linhas)


# --- A saída -----------------------------------------------------------------------------------


def _impressao(*partes: bytes) -> str:
    return hashlib.sha256(b"\0".join(partes)).hexdigest()[:12]


def cabecalho(modelo: str) -> dict[str, str]:
    codigo = [Path(m.__file__).read_bytes() for m in (confronto, limites)]
    return {
        "modelo": modelo,
        "confronto": _impressao(*(c.replace(b"\r\n", b"\n") for c in codigo)),
        "casos": _impressao(CASOS.read_bytes().replace(b"\r\n", b"\n")),
    }


def ler_saida(arquivo: Path) -> tuple[dict[str, str], list[Medida]]:
    """O cabeçalho e a última medida de cada caso e vez: a nova substitui a que falhou."""
    primeira, *linhas = arquivo.read_text(encoding="utf-8").splitlines()
    medidas = (Medida.model_validate_json(linha) for linha in linhas)
    return json.loads(primeira), list({(m.caso, m.vez): m for m in medidas}.values())


def preparar_saida(arquivo: Path, atual: dict[str, str]) -> set[tuple[str, int]]:
    """Cria a saída, ou diz o que ela já tem. As falhas rodam de novo."""
    if not arquivo.exists():
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(json.dumps(atual, ensure_ascii=False) + "\n", encoding="utf-8")
        return set()
    antes, medidas = ler_saida(arquivo)
    if mudou := [k for k in atual if antes.get(k) != atual[k]]:
        raise ValueError(f"{arquivo} é de outra medição (mudou: {', '.join(mudou)}); use outra")
    return {(m.caso, m.vez) for m in medidas if m.falha is None}


def rodar(tarefas: list[tuple[Caso, int]], modelo: Modelo, arquivo: Path, paralelo: int) -> None:
    """Grava cada medida assim que ela sai. Se as primeiras só falham, para: o modelo não está
    ao alcance, e as outras falhariam igual."""
    alguma_boa = False
    with ThreadPoolExecutor(paralelo) as fila, arquivo.open("a", encoding="utf-8") as saida:
        futuros = [fila.submit(medir, caso, vez, modelo) for caso, vez in tarefas]
        for n, futuro in enumerate(as_completed(futuros), 1):
            m = futuro.result()
            saida.write(m.model_dump_json() + "\n")
            saida.flush()
            alguma_boa = alguma_boa or m.falha is None
            print(f"{n}/{len(futuros)} {m.caso}: {m.falha or 'medido'}", file=sys.stderr)
            if n >= paralelo and not alguma_boa:
                fila.shutdown(wait=False, cancel_futures=True)
                print("Parei: o modelo não respondeu a nenhum caso.", file=sys.stderr)
                break


def _positivo(texto: str) -> int:
    if (n := int(texto)) < 1:
        raise argparse.ArgumentTypeError("use um número maior que zero")
    return n


def main(argv: list[str] | None = None) -> int:
    for fluxo in (sys.stdout, sys.stderr):
        fluxo.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Mede as contradições que o confronto deixa passar.")
    p.add_argument("--sem-modelo", action="store_true", help="mede só o que o código acha")
    p.add_argument("--claude", default="claude", help="executável do Claude Code (o padrão)")
    p.add_argument("--gateway", help=f"URL do gateway, sem /v1; a chave vem de {CHAVE}")
    p.add_argument("--formato", choices=("anthropic", "openai"), default="anthropic")
    p.add_argument("--modelo", help="nome do modelo; no Claude Code, o padrão é o do nível forte")
    p.add_argument("--tipo", action="append", choices=TIPOS, help="só este tipo; pode repetir")
    p.add_argument("--vezes", type=_positivo, default=1, help="vezes que cada caso roda")
    p.add_argument("--paralelo", type=_positivo, default=4, help="casos ao mesmo tempo")
    p.add_argument("--saida", type=Path, help="arquivo .jsonl; se existe, continua de onde parou")
    p.add_argument("--relatorio", type=Path, metavar="SAIDA", help="só mostra uma saída pronta")
    args = p.parse_args(argv)
    if args.relatorio is not None:
        topo, medidas = ler_saida(args.relatorio)
        print(relatorio(topo["modelo"], medidas))
        return 0
    arquivo = args.saida or Path("data/confronto", f"{datetime.now():%Y-%m-%d-%H%M%S}.jsonl")
    try:
        modelo = escolher_modelo(args)
        feitas = preparar_saida(arquivo, cabecalho(modelo.nome))
    except (ValueError, OSError) as exc:
        p.error(str(exc))
    tarefas = [
        (caso, vez)
        for vez in range(1, args.vezes + 1)
        for caso in ler_casos()
        if (args.tipo is None or caso.tipo in args.tipo) and (caso.id, vez) not in feitas
    ]
    rodar(tarefas, modelo, arquivo, args.paralelo)
    _, medidas = ler_saida(arquivo)
    print(relatorio(modelo.nome, medidas))
    print(f"\nSaída: {arquivo}")
    return 1 if any(m.falha for m in medidas) else 0


if __name__ == "__main__":
    sys.exit(main())
