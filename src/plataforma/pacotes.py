"""O pacote que leva agentes, skills e workflows de uma instalação para outra.

Formato, versão 1: um arquivo JSON
  {formato: "plataforma-de-agentes/pacote", versao_do_formato: 1, exportado_em,
   agentes: [AgenteNoPacote], skills: [Skill], workflows: [WorkflowNoPacote]}
- O agente no pacote cita as skills pelo nome, e a fase do workflow cita o agente pelo nome,
  porque o número muda de uma instalação para outra. Exportar um workflow leva junto os agentes
  das fases, e exportar um agente leva junto as skills que ele fixa.
- A lista workflows existia vazia desde a U2; o formato continua na versão 1.
- O pacote não tem lugar para mandates, configurações nem segredos: o modelo recusa campo a mais.

O arquivo importado é dado externo. `ler` confere JSON, formato, versão e campos e devolve um
Pacote, ou PacoteRecusado com a frase para o arquiteto. Nada no pacote é executado: é texto que
vira cadastro.

A importação devolve um ItemImportado por item, com o desfecho: novo, substituido (versão nova
do que já existia), igual (substituir pedido, mas o conteúdo já era o mesmo), pulado ou copia
(manter os dois, com outro nome)."""

import json
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BeforeValidator, Field, ValidationError, model_validator
from pydantic_core import PydanticCustomError

from plataforma.cadastros import (
    AGENTES,
    SKILLS,
    WORKFLOWS,
    Agente,
    AgenteBase,
    Cadastro,
    Fase,
    FaseBase,
    NomeDaSkill,
    Sessao,
    Skill,
    Tipo,
    Workflow,
    WorkflowBase,
    _Formato,
    _sem_repetir,
    _texto,
    chave_do_nome,
    fases_na_medida,
)

FORMATO = "plataforma-de-agentes/pacote"
VERSAO = 1
LIMITE = 1024 * 1024
NOTA = "Importada de um pacote"
TipoNoPacote = Literal["agente", "skill", "workflow"]
Escolha = Literal["pular", "substituir", "manter_os_dois"]
Desfecho = Literal["novo", "substituido", "igual", "pulado", "copia"]


NomeDoAgente = Annotated[str, _texto("Diga o nome do agente da fase.", 120)]


class PacoteRecusado(Exception):
    pass


class PacoteGrande(PacoteRecusado):
    pass


GRANDE = "O pacote passa de 1 MB. Exporte menos agentes, skills e workflows por pacote."


class AgenteNoPacote(AgenteBase):
    skills: Annotated[list[NomeDaSkill], Field(max_length=200), AfterValidator(_sem_repetir)]


class FaseNoPacote(FaseBase):
    agente: NomeDoAgente


class WorkflowNoPacote(WorkflowBase):
    fases: Annotated[list[FaseNoPacote], BeforeValidator(fases_na_medida)]


class Pacote(_Formato):
    formato: Literal["plataforma-de-agentes/pacote"]
    versao_do_formato: Literal[1]
    exportado_em: datetime
    agentes: Annotated[list[AgenteNoPacote], Field(max_length=500)]
    skills: Annotated[list[Skill], Field(max_length=500)]
    workflows: Annotated[list[WorkflowNoPacote], Field(max_length=500)] = []

    @model_validator(mode="after")
    def _coerente(self) -> "Pacote":
        grupos = (
            ("mais de um agente chamado", [a.nome for a in self.agentes]),
            ("mais de uma skill chamada", [s.nome for s in self.skills]),
            ("mais de um workflow chamado", [w.nome for w in self.workflows]),
        )
        for frase, nomes in grupos:
            vistos: set[str] = set()
            for nome in nomes:
                if chave_do_nome(nome) in vistos:
                    raise PydanticCustomError("campo", f"O pacote tem {frase} “{nome}”.")
                vistos.add(chave_do_nome(nome))
        tem = {chave_do_nome(s.nome) for s in self.skills}
        for agente in self.agentes:
            for nome in agente.skills:
                if chave_do_nome(nome) not in tem:
                    raise PydanticCustomError(
                        "campo",
                        f"O agente “{agente.nome}” fixa a skill “{nome}”, que não está no pacote.",
                    )
        agentes = {chave_do_nome(a.nome) for a in self.agentes}
        for workflow in self.workflows:
            for fase in workflow.fases:
                if chave_do_nome(fase.agente) not in agentes:
                    raise PydanticCustomError(
                        "campo",
                        f"O workflow “{workflow.nome}” usa o agente “{fase.agente}”, que não está "
                        "no pacote.",
                    )
        return self


class ItemDaPrevia(_Formato):
    tipo: TipoNoPacote
    nome: str
    existe: bool


class Previa(_Formato):
    itens: list[ItemDaPrevia]


class EscolhaDoItem(_Formato):
    tipo: TipoNoPacote
    nome: str
    escolha: Escolha


class ItemImportado(_Formato):
    tipo: TipoNoPacote
    nome: str
    desfecho: Desfecho
    nome_final: str
    codigo: str


class Importacao(_Formato):
    itens: list[ItemImportado]


class PedidoDeImportacao(_Formato):
    pacote: dict[str, Any]
    escolhas: Annotated[list[EscolhaDoItem], Field(max_length=1000)] = []


def json_de(corpo: bytes) -> Any:
    try:
        return json.loads(corpo)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise PacoteRecusado(
            "Este arquivo não é um pacote da plataforma de agentes: não é JSON."
        ) from None


def pedido(dados: Any) -> PedidoDeImportacao:
    try:
        return PedidoDeImportacao.model_validate(dados)
    except ValidationError as erro:
        primeiro = erro.errors(include_url=False)[0]
        raise PacoteRecusado(
            f"O pedido de importação não é válido. {_onde(primeiro['loc'])}{primeiro['msg']}"
        ) from None


def _onde(local: tuple[int | str, ...]) -> str:
    partes = [f"{p + 1}" if isinstance(p, int) else str(p) for p in local]
    return f"{' › '.join(partes)}: " if partes else ""


def ler(dados: Any) -> Pacote:
    """O pacote validado, ou PacoteRecusado com o primeiro problema numa frase."""
    if not isinstance(dados, dict) or dados.get("formato") != FORMATO:
        raise PacoteRecusado("Este arquivo não é um pacote da plataforma de agentes.")
    versao = dados.get("versao_do_formato")
    if type(versao) is int and versao > VERSAO:
        raise PacoteRecusado(
            f"Este pacote usa a versão {versao} do formato, e esta plataforma lê até a versão "
            f"{VERSAO}. Atualize a plataforma para importar."
        )
    if versao != VERSAO or type(versao) is not int:
        raise PacoteRecusado("Este pacote não diz uma versão do formato que a plataforma conheça.")
    try:
        return Pacote.model_validate(dados)
    except ValidationError as erro:
        primeiro = erro.errors(include_url=False)[0]
        mensagem = primeiro["msg"]
        if primeiro["type"] == "extra_forbidden":
            mensagem = "a plataforma não conhece este campo."
        raise PacoteRecusado(
            f"Este pacote não é válido. {_onde(primeiro['loc'])}{mensagem}"
        ) from None


def exportar(
    agentes: list[Cadastro[Agente]],
    skills: list[Cadastro[Skill]],
    workflows: list[Cadastro[Workflow]],
    todos_os_agentes: list[Cadastro[Agente]],
    todas_as_skills: list[Cadastro[Skill]],
    agora: datetime,
) -> Pacote:
    """Os itens escolhidos, mais os agentes que esses workflows usam e as skills que os agentes
    fixam, na ordem dos números."""
    agente_do_numero = {a.numero: a for a in todos_os_agentes}
    usados = (f.agente for w in workflows for f in w.conteudo.fases)
    levados = [agente_do_numero[n] for n in sorted({*(a.numero for a in agentes), *usados})]
    nome_da_skill = {s.numero: s.conteudo for s in todas_as_skills}
    fixas = (n for a in levados for n in a.conteudo.skills)
    numeros = sorted({*(s.numero for s in skills), *fixas})
    return Pacote(
        formato=FORMATO,
        versao_do_formato=VERSAO,
        exportado_em=agora,
        agentes=[
            AgenteNoPacote(
                **a.conteudo.model_dump(exclude={"skills"}),
                skills=[nome_da_skill[n].nome for n in a.conteudo.skills],
            )
            for a in levados
        ],
        skills=[nome_da_skill[n] for n in numeros],
        workflows=[
            WorkflowNoPacote(
                **w.conteudo.model_dump(exclude={"fases"}),
                fases=[
                    FaseNoPacote(
                        **f.model_dump(exclude={"agente"}),
                        agente=agente_do_numero[f.agente].conteudo.nome,
                    )
                    for f in w.conteudo.fases
                ],
            )
            for w in workflows
        ],
    )


def previa(sessao: Sessao, pacote: Pacote) -> Previa:
    return Previa(
        itens=[
            ItemDaPrevia(
                tipo=tipo, nome=nome, existe=sessao.numero_do_nome(cadastro, nome) is not None
            )
            for tipo, cadastro, nome in _itens(pacote)
        ]
    )


def _itens(pacote: Pacote) -> list[tuple[TipoNoPacote, Tipo, str]]:
    return [
        *(("agente", AGENTES, a.nome) for a in pacote.agentes),
        *(("skill", SKILLS, s.nome) for s in pacote.skills),
        *(("workflow", WORKFLOWS, w.nome) for w in pacote.workflows),
    ]


def importar(sessao: Sessao, pacote: Pacote, escolhas: list[EscolhaDoItem]) -> Importacao:
    """Skills primeiro, para os agentes acharem o número delas, e agentes antes dos workflows,
    pelo mesmo motivo; a resposta segue a ordem da prévia. Roda numa sessão só: um item recusado
    desfaz a importação inteira."""
    escolha = {(e.tipo, chave_do_nome(e.nome)): e.escolha for e in escolhas}
    nomes_das_skills = {chave_do_nome(s.nome) for s in pacote.skills}
    nomes_dos_agentes = {chave_do_nome(a.nome) for a in pacote.agentes}
    numero_da_skill: dict[str, int] = {}
    das_skills: list[ItemImportado] = []
    for skill in pacote.skills:
        item, numero = _um(sessao, SKILLS, "skill", skill, escolha, nomes_das_skills)
        numero_da_skill[chave_do_nome(skill.nome)] = numero
        das_skills.append(item)
    numero_do_agente: dict[str, int] = {}
    dos_agentes: list[ItemImportado] = []
    for agente in pacote.agentes:
        item, numero = _um(
            sessao,
            AGENTES,
            "agente",
            Agente(
                **agente.model_dump(exclude={"skills"}),
                skills=[numero_da_skill[chave_do_nome(n)] for n in agente.skills],
            ),
            escolha,
            nomes_dos_agentes,
        )
        numero_do_agente[chave_do_nome(agente.nome)] = numero
        dos_agentes.append(item)
    nomes_dos_workflows = {chave_do_nome(w.nome) for w in pacote.workflows}
    dos_workflows = [
        _um(
            sessao,
            WORKFLOWS,
            "workflow",
            Workflow(
                **workflow.model_dump(exclude={"fases"}),
                fases=[
                    Fase(
                        **fase.model_dump(exclude={"agente"}),
                        agente=numero_do_agente[chave_do_nome(fase.agente)],
                    )
                    for fase in workflow.fases
                ],
            ),
            escolha,
            nomes_dos_workflows,
        )[0]
        for workflow in pacote.workflows
    ]
    return Importacao(itens=[*dos_agentes, *das_skills, *dos_workflows])


def _um(
    sessao: Sessao,
    tipo: Tipo,
    rotulo: TipoNoPacote,
    conteudo: Skill | Agente | Workflow,
    escolha: dict[tuple[str, str], Escolha],
    do_pacote: set[str],
) -> tuple[ItemImportado, int]:
    nome = conteudo.nome
    existente = sessao.numero_do_nome(tipo, nome)
    if existente is None:
        return _item(rotulo, nome, "novo", sessao.criar(tipo, conteudo, NOTA))
    match escolha.get((rotulo, chave_do_nome(nome))):
        case "pular":
            return _item(rotulo, nome, "pulado", sessao.ler(tipo, existente))
        case "substituir":
            antes = sessao.ler(tipo, existente).versao
            atual = sessao.editar(tipo, existente, conteudo, NOTA)
            return _item(rotulo, nome, "igual" if atual.versao == antes else "substituido", atual)
        case "manter_os_dois":
            copia = conteudo.model_copy(update={"nome": _nome_livre(sessao, tipo, nome, do_pacote)})
            return _item(rotulo, nome, "copia", sessao.criar(tipo, copia, NOTA))
    raise PacoteRecusado(f"Escolha o que fazer com {tipo.o} “{nome}”, que já existe aqui.")


def _item(
    rotulo: TipoNoPacote, nome: str, desfecho: Desfecho, cadastro: Cadastro
) -> tuple[ItemImportado, int]:
    item = ItemImportado(
        tipo=rotulo,
        nome=nome,
        desfecho=desfecho,
        nome_final=cadastro.conteudo.nome,
        codigo=cadastro.codigo,
    )
    return item, cadastro.numero


def _nome_livre(sessao: Sessao, tipo: Tipo, nome: str, do_pacote: set[str]) -> str:
    """“Nome (importado)”, ou com um número quando esse também existe, aqui ou no próprio
    pacote (as chaves de `do_pacote`), dentro de 120 letras."""
    n = 1
    while True:
        sufixo = " (importado)" if n == 1 else f" (importado {n})"
        candidato = nome[: 120 - len(sufixo)].rstrip() + sufixo
        livre = chave_do_nome(candidato) not in do_pacote
        if livre and sessao.numero_do_nome(tipo, candidato) is None:
            return candidato
        n += 1
