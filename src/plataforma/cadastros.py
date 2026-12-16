"""Mandates, skills, agentes e workflows: o conteúdo de cada um e um só mecanismo de versões.

Formato dos dados:
- Um cadastro é (tipo, numero). O número é sequencial por tipo e nunca volta: excluir o MAN-03
  não faz o próximo mandate virar MAN-03 de novo, e um ADR antigo continua citando a regra certa.
- Cada edição grava uma Versao{versao, em, nota, conteudo} com o conteúdo inteiro, validado pelo
  modelo do tipo. A versão atual é a de maior número. Salvar o mesmo conteúdo não cria versão.
- Uma Referencia(campo, tipo, numero) liga um cadastro a outro: o agente cita as skills fixas pelo
  número, e cada fase do workflow cita o agente dela. Gravar exige que a referência exista;
  excluir é recusado enquanto a versão atual de outro cadastro cita o excluído.
- Workflow{nome, descricao, fases[Fase{nome, agente, instrucao, artefatos, portao}]}: as fases
  rodam na ordem da lista. `artefatos` são os que a fase espera do agente; `portao` é None ou
  Portao{criterio}, o veredito que o agente dá no fim da fase. O veredito marca a execução e ela
  segue (execucoes.py).
- Skills, agentes e workflows têm nome único, sem diferença de maiúsculas; mandates têm código.

O que muda de um tipo para outro fica no registro `Tipo`, não em ramos espalhados."""

import threading
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any, Generic, Literal, NamedTuple, TypeVar

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field
from pydantic_core import PydanticCustomError
from sqlalchemy import (
    JSON,
    Column,
    Connection,
    DateTime,
    Engine,
    Integer,
    MetaData,
    String,
    Table,
    delete,
    func,
    insert,
    select,
    update,
)

from plataforma.configuracoes import CamposInvalidos, utf8


class _Formato(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


def _texto(vazio: str, maximo: int) -> AfterValidator:
    def validar(texto: str) -> str:
        texto = utf8(texto.strip())
        if not texto:
            raise PydanticCustomError("campo", vazio)
        if len(texto) > maximo:
            raise PydanticCustomError("campo", f"Use até {maximo} caracteres.")
        return texto

    return AfterValidator(validar)


T = TypeVar("T")

Numero = Annotated[int, Field(ge=1, le=2**63 - 1)]
"""O número de um cadastro, dentro do INTEGER do SQLite: acima disso o banco nem procura."""


def _sem_repetir(itens: list[T]) -> list[T]:
    return list(dict.fromkeys(itens))


def _espaco(chave: str) -> str:
    chave = utf8(chave.strip())
    if not chave or len(chave) > 255 or any(c.isspace() or c == "," for c in chave):
        raise PydanticCustomError("campo", "Use a chave do espaço, como ARQ.")
    return chave


def _ao_menos_um(espacos: list[str]) -> list[str]:
    if not espacos:
        raise PydanticCustomError(
            "campo", "Marque ao menos um espaço do Confluence, ou desligue a fonte."
        )
    return espacos


Categoria = Literal[
    "Integração", "Dados", "Segurança", "Resiliência", "Observabilidade", "Plataforma"
]
Nivel = Literal["rapido", "padrao", "forte"]
Artefato = Literal["curadoria", "adr", "fluxo", "c4", "sequencia"]
Espacos = Annotated[
    list[Annotated[str, AfterValidator(_espaco)]],
    Field(max_length=200),
    AfterValidator(_sem_repetir),
    AfterValidator(_ao_menos_um),
]
NomeDaSkill = Annotated[str, _texto("Dê um nome à skill.", 120)]
Nota = Annotated[str, Field(max_length=200), AfterValidator(str.strip)]


class Mandate(_Formato):
    titulo: Annotated[str, _texto("Dê um título ao mandate.", 200)]
    categoria: Categoria
    texto: Annotated[str, _texto("Escreva o texto do mandate.", 20_000)]


class Skill(_Formato):
    nome: NomeDaSkill
    descricao: Annotated[
        str, _texto("Escreva a descrição: é por ela que o agente decide se a skill serve.", 2_000)
    ]
    instrucoes: Annotated[str, _texto("Escreva as instruções da skill.", 50_000)]


class Fontes(_Formato):
    mandates: bool
    jira: bool
    # None: a fonte está desligada. A lista: os espaços que o agente lê.
    confluence: Espacos | None


class AgenteBase(_Formato):
    """O agente sem as skills fixas, que cada lado cita do seu jeito: o banco pelo número, o
    pacote pelo nome."""

    nome: Annotated[str, _texto("Dê um nome ao agente.", 120)]
    descricao: Annotated[
        str,
        _texto("Escreva a descrição: é por ela que você escolhe o agente numa fase.", 2_000),
    ]
    instrucoes: Annotated[str, _texto("Escreva as instruções do agente.", 50_000)]
    fontes: Fontes
    escolher_skills: bool
    artefatos: Annotated[list[Artefato], Field(max_length=20), AfterValidator(_sem_repetir)]
    nivel: Nivel


class Agente(AgenteBase):
    skills: Annotated[list[Numero], Field(max_length=200), AfterValidator(_sem_repetir)]


FASES = 20


def _escolhido(valor: Any) -> Any:
    if valor is None:
        raise PydanticCustomError("campo", "Escolha o agente desta fase.")
    return valor


def fases_na_medida(fases: Any) -> Any:
    """Antes de validar cada fase: uma lista longa demais é recusada sem ler as fases."""
    if isinstance(fases, list) and not fases:
        raise PydanticCustomError("campo", "Adicione ao menos uma fase.")
    if isinstance(fases, list) and len(fases) > FASES:
        raise PydanticCustomError("campo", f"Use até {FASES} fases.")
    return fases


class Portao(_Formato):
    criterio: Annotated[str, _texto("Escreva o critério do portão.", 1_000)]


class FaseBase(_Formato):
    """A fase sem o agente, que cada lado cita do seu jeito: o banco pelo número, o pacote
    pelo nome."""

    nome: Annotated[str, _texto("Dê um nome à fase.", 120)]
    instrucao: Annotated[str, _texto("Escreva a instrução da fase.", 20_000)]
    artefatos: Annotated[list[Artefato], Field(max_length=20), AfterValidator(_sem_repetir)]
    portao: Portao | None


class Fase(FaseBase):
    agente: Annotated[Numero, BeforeValidator(_escolhido)]


class WorkflowBase(_Formato):
    nome: Annotated[str, _texto("Dê um nome ao workflow.", 120)]
    descricao: Annotated[str, _texto("Escreva a descrição do workflow.", 2_000)]


class Workflow(WorkflowBase):
    fases: Annotated[list[Fase], BeforeValidator(fases_na_medida)]


C = TypeVar("C", bound=_Formato)


class Cadastro(_Formato, Generic[C]):
    """Um cadastro na versão atual, como a API devolve."""

    numero: int
    codigo: str
    versao: int
    em: datetime
    conteudo: C


class Versao(_Formato, Generic[C]):
    versao: int
    em: datetime
    nota: str
    conteudo: C


class Enviado(_Formato, Generic[C]):
    """O que a web envia ao criar ou editar: o conteúdo inteiro e, opcional, o que mudou."""

    conteudo: C
    nota: Nota = ""


class Referencia(NamedTuple):
    campo: str
    tipo: "Tipo"
    numero: int


@dataclass(frozen=True, eq=False)
class Tipo(Generic[C]):
    chave: str
    rota: str
    modelo: type[C]
    codigo: Callable[[int], str]
    o: str
    um: str
    nome: Callable[[C], str] | None = None
    referencias: Callable[[C], Iterable[Referencia]] = field(default=lambda _: ())
    em_uso: Callable[[str, list[str]], str] | None = None

    @property
    def visto(self) -> type[Cadastro[C]]:
        return Cadastro[self.modelo]

    def nao_achei(self, numero: int) -> "NaoExiste":
        return NaoExiste(f"Não achei {self.o} {self.codigo(numero)} nesta instalação.")


def _e(nomes: list[str]) -> str:
    return nomes[0] if len(nomes) == 1 else f"{', '.join(nomes[:-1])} e {nomes[-1]}"


def _agente_em_uso(nome: str, workflows: list[str]) -> str:
    if len(workflows) == 1:
        return (
            f"O agente “{nome}” está no workflow {workflows[0]}. "
            "Tire o agente das fases desse workflow antes de excluir."
        )
    return (
        f"O agente “{nome}” está nos workflows {_e(workflows)}. "
        "Tire o agente das fases desses workflows antes de excluir."
    )


def _skill_em_uso(nome: str, agentes: list[str]) -> str:
    if len(agentes) == 1:
        return (
            f"A skill “{nome}” é fixa no agente {agentes[0]}. "
            "Tire a skill desse agente antes de excluir."
        )
    return (
        f"A skill “{nome}” é fixa nos agentes {_e(agentes)}. "
        "Tire a skill desses agentes antes de excluir."
    )


MANDATES: Tipo[Mandate] = Tipo(
    "mandate", "mandates", Mandate, lambda n: f"MAN-{n:02d}", "o mandate", "um mandate"
)
SKILLS: Tipo[Skill] = Tipo(
    "skill",
    "skills",
    Skill,
    lambda n: f"S{n}",
    "a skill",
    "uma skill",
    nome=lambda s: s.nome,
    em_uso=_skill_em_uso,
)
AGENTES: Tipo[Agente] = Tipo(
    "agente",
    "agentes",
    Agente,
    str,
    "o agente",
    "um agente",
    nome=lambda a: a.nome,
    referencias=lambda a: (Referencia("skills", SKILLS, n) for n in a.skills),
    em_uso=_agente_em_uso,
)
WORKFLOWS: Tipo[Workflow] = Tipo(
    "workflow",
    "workflows",
    Workflow,
    lambda n: f"W{n}",
    "o workflow",
    "um workflow",
    nome=lambda w: w.nome,
    referencias=lambda w: (
        Referencia(f"fases.{i}.agente", AGENTES, f.agente) for i, f in enumerate(w.fases)
    ),
)
TIPOS = (MANDATES, SKILLS, AGENTES, WORKFLOWS)


class NaoExiste(Exception):
    pass


class EmUso(Exception):
    pass


META = MetaData()
CADASTROS = Table(
    "cadastros",
    META,
    Column("tipo", String(20), primary_key=True),
    Column("numero", Integer, primary_key=True),
    Column("chave", String(200)),
)
VERSOES = Table(
    "versoes",
    META,
    Column("tipo", String(20), primary_key=True),
    Column("numero", Integer, primary_key=True),
    Column("versao", Integer, primary_key=True),
    Column("conteudo", JSON, nullable=False),
    Column("nota", String(200), nullable=False),
    Column("criada_em", DateTime(timezone=True), nullable=False),
)
SEQUENCIAS = Table(
    "sequencias",
    META,
    Column("tipo", String(20), primary_key=True),
    Column("ultimo", Integer, nullable=False),
)


def chave_do_nome(nome: str) -> str:
    return " ".join(nome.split()).casefold()


def _utc(momento: datetime) -> datetime:
    """O SQLite devolve a hora sem fuso; ela foi gravada em UTC."""
    return momento if momento.tzinfo else momento.replace(tzinfo=UTC)


class Sessao:
    """As operações sobre os cadastros dentro de uma transação."""

    def __init__(self, conexao: Connection):
        self._c = conexao

    def listar(self, tipo: Tipo[C]) -> list[Cadastro[C]]:
        atual = (
            select(VERSOES.c.numero, func.max(VERSOES.c.versao).label("versao"))
            .where(VERSOES.c.tipo == tipo.chave)
            .group_by(VERSOES.c.numero)
            .subquery()
        )
        linhas = self._c.execute(
            select(VERSOES)
            .join(
                atual,
                (VERSOES.c.numero == atual.c.numero) & (VERSOES.c.versao == atual.c.versao),
            )
            .where(VERSOES.c.tipo == tipo.chave)
            .order_by(VERSOES.c.numero)
        )
        return [self._cadastro(tipo, linha) for linha in linhas]

    def versoes(self, tipo: Tipo[C], numero: int) -> list[Versao[C]]:
        linhas = self._versoes(tipo, numero)
        return [
            Versao[tipo.modelo](
                versao=linha.versao,
                em=_utc(linha.criada_em),
                nota=linha.nota,
                conteudo=tipo.modelo.model_validate(linha.conteudo),
            )
            for linha in linhas
        ]

    def ler(self, tipo: Tipo[C], numero: int) -> Cadastro[C]:
        return self._cadastro(tipo, self._versoes(tipo, numero)[-1])

    def numero_do_nome(self, tipo: Tipo[C], nome: str) -> int | None:
        return self._c.scalar(
            select(CADASTROS.c.numero).where(
                CADASTROS.c.tipo == tipo.chave, CADASTROS.c.chave == chave_do_nome(nome)
            )
        )

    def criar(self, tipo: Tipo[C], conteudo: C, nota: str = "") -> Cadastro[C]:
        self._conferir(tipo, conteudo, None)
        ultimo = self._c.scalar(select(SEQUENCIAS.c.ultimo).where(SEQUENCIAS.c.tipo == tipo.chave))
        numero = (ultimo or 0) + 1
        if ultimo is None:
            self._c.execute(insert(SEQUENCIAS).values(tipo=tipo.chave, ultimo=numero))
        else:
            self._c.execute(
                update(SEQUENCIAS).where(SEQUENCIAS.c.tipo == tipo.chave).values(ultimo=numero)
            )
        self._c.execute(
            insert(CADASTROS).values(
                tipo=tipo.chave, numero=numero, chave=self._chave(tipo, conteudo)
            )
        )
        self._gravar(tipo, numero, 1, conteudo, nota)
        return self.ler(tipo, numero)

    def editar(self, tipo: Tipo[C], numero: int, conteudo: C, nota: str = "") -> Cadastro[C]:
        atual = self.ler(tipo, numero)
        if atual.conteudo == conteudo:
            return atual
        self._conferir(tipo, conteudo, numero)
        self._c.execute(
            update(CADASTROS)
            .where(CADASTROS.c.tipo == tipo.chave, CADASTROS.c.numero == numero)
            .values(chave=self._chave(tipo, conteudo))
        )
        self._gravar(tipo, numero, atual.versao + 1, conteudo, nota)
        return self.ler(tipo, numero)

    def excluir(self, tipo: Tipo[C], numero: int) -> None:
        atual = self.ler(tipo, numero)
        quem = self._quem_usa(tipo, numero)
        if quem and tipo.em_uso is not None:
            nome = tipo.nome(atual.conteudo) if tipo.nome else atual.codigo
            raise EmUso(tipo.em_uso(nome, quem))
        for tabela in (VERSOES, CADASTROS):
            self._c.execute(
                delete(tabela).where(tabela.c.tipo == tipo.chave, tabela.c.numero == numero)
            )

    def _quem_usa(self, alvo: Tipo, numero: int) -> list[str]:
        return [
            outro.nome(cadastro.conteudo) if outro.nome else cadastro.codigo
            for outro in TIPOS
            for cadastro in self.listar(outro)
            if any(r[1:] == (alvo, numero) for r in outro.referencias(cadastro.conteudo))
        ]

    def _conferir(self, tipo: Tipo[C], conteudo: C, numero: int | None) -> None:
        campos: dict[str, str] = {}
        if tipo.nome is not None:
            dono = self.numero_do_nome(tipo, tipo.nome(conteudo))
            if dono is not None and dono != numero:
                campos["nome"] = f"Já existe {tipo.um} com este nome."
        for ref in tipo.referencias(conteudo):
            existe = self._c.scalar(
                select(CADASTROS.c.numero).where(
                    CADASTROS.c.tipo == ref.tipo.chave, CADASTROS.c.numero == ref.numero
                )
            )
            if existe is None:
                campos.setdefault(
                    ref.campo,
                    f"{ref.tipo.o.capitalize()} {ref.tipo.codigo(ref.numero)} não existe mais. "
                    "Recarregue a página.",
                )
        if campos:
            raise CamposInvalidos(campos)

    def _chave(self, tipo: Tipo[C], conteudo: C) -> str | None:
        return chave_do_nome(tipo.nome(conteudo)) if tipo.nome else None

    def _gravar(self, tipo: Tipo[C], numero: int, versao: int, conteudo: C, nota: str) -> None:
        self._c.execute(
            insert(VERSOES).values(
                tipo=tipo.chave,
                numero=numero,
                versao=versao,
                conteudo=conteudo.model_dump(mode="json"),
                nota=nota,
                criada_em=datetime.now(UTC),
            )
        )

    def _versoes(self, tipo: Tipo, numero: int):
        linhas = self._c.execute(
            select(VERSOES)
            .where(VERSOES.c.tipo == tipo.chave, VERSOES.c.numero == numero)
            .order_by(VERSOES.c.versao)
        ).all()
        if not linhas:
            raise tipo.nao_achei(numero)
        return linhas

    def _cadastro(self, tipo: Tipo[C], linha) -> Cadastro[C]:
        return tipo.visto(
            numero=linha.numero,
            codigo=tipo.codigo(linha.numero),
            versao=linha.versao,
            em=_utc(linha.criada_em),
            conteudo=tipo.modelo.model_validate(linha.conteudo),
        )


class Cadastros:
    """A porta dos cadastros. Uma sessão por vez: a trava faz a conferência (nome único,
    referência existente, skill em uso) e a escrita valerem juntas."""

    def __init__(self, banco: Engine):
        self._banco = banco
        self._trava = threading.Lock()

    @contextmanager
    def sessao(self) -> Iterator[Sessao]:
        with self._trava, self._banco.begin() as conexao:
            yield Sessao(conexao)
