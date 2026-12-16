"""A conversa do arquiteto com um agente isolado, fora de qualquer workflow.

Formato dos dados (nenhum segredo entra aqui):
- Conversa{id, agente: AgenteDaConversa{numero, versao, nome, versao_atual}, titulo, criada_em,
  mensagens}. A conversa fica presa à versão do agente que a começou: toda resposta dela usa essa
  versão, mesmo depois de o agente ganhar outra. `versao_atual` é None quando o agente foi
  excluído, e aí a conversa fica só para leitura.
- Mensagem é uma união pelo `tipo`, que diz quem fala e em que estado:
  - Arquiteto{texto, em}: o arquiteto falou.
  - Pensando{em, andamento, rastro}: o agente ainda responde; o andamento cresce a cada ferramenta.
  - Resposta{em, texto, uso, andamento, rastro}: o agente respondeu.
  - Falha{em, titulo, linhas, uso, andamento, rastro}: a resposta não veio, e as linhas dizem por
    quê. `uso` é None quando o provedor não informou o gasto, como no fim anormal do claude.
- Uso{tokens_entrada, tokens_saida, custo_usd}: o custo é None quando o provedor não o informa.
- Rastro{skills, fontes, recusas, artefatos}: SkillUsada{codigo, nome, versao, como, motivo},
  com `como` fixa ou escolhida e o motivo da escolha; FonteLida{tipo, id, titulo}, com tipo
  mandate, jira ou confluence; Recusa{ferramenta, alvo, texto}, o que o agente pediu e não leu, e
  por quê; Entregue{id, versao, tipo, titulo}, cada artefato que o agente entregou no turno, na
  versão gravada. O artefato fica no armazém de artefatos, com a conversa como origem.

As mensagens ficam numa tabela, uma linha por mensagem, com o JSON validado. A resposta corre
numa thread; a tela consulta a conversa até a última mensagem sair de Pensando."""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Literal, NamedTuple, TypeAlias

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, TypeAdapter
from pydantic_core import PydanticCustomError
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Engine,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    func,
    insert,
    select,
    update,
)

from plataforma.artefatos import Autor, Entregue, Origem
from plataforma.cadastros import AGENTES, Agente, Cadastros, NaoExiste
from plataforma.configuracoes import utf8

logger = logging.getLogger(__name__)


class _Formato(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Uso(_Formato):
    tokens_entrada: int
    tokens_saida: int
    custo_usd: float | None


class SkillUsada(_Formato):
    codigo: str
    nome: str
    versao: int
    como: Literal["fixa", "escolhida"]
    motivo: str | None


class FonteLida(_Formato):
    tipo: Literal["mandate", "jira", "confluence"]
    id: str
    titulo: str


class Recusa(_Formato):
    ferramenta: str
    alvo: str
    texto: str


class Rastro(_Formato):
    skills: list[SkillUsada] = []
    fontes: list[FonteLida] = []
    recusas: list[Recusa] = []
    artefatos: list[Entregue] = []


class Arquiteto(_Formato):
    tipo: Literal["arquiteto"] = "arquiteto"
    texto: str
    em: datetime


class Pensando(_Formato):
    tipo: Literal["pensando"] = "pensando"
    em: datetime
    andamento: list[str] = []
    rastro: Rastro = Rastro()


class Resposta(_Formato):
    tipo: Literal["resposta"] = "resposta"
    em: datetime
    texto: str
    uso: Uso
    andamento: list[str]
    rastro: Rastro


class Falha(_Formato):
    tipo: Literal["falha"] = "falha"
    em: datetime
    titulo: str
    linhas: list[str]
    uso: Uso | None
    andamento: list[str]
    rastro: Rastro


Mensagem: TypeAlias = Annotated[
    Arquiteto | Pensando | Resposta | Falha, Field(discriminator="tipo")
]
Final: TypeAlias = Resposta | Falha
LER_MENSAGEM: TypeAdapter[Arquiteto | Pensando | Resposta | Falha] = TypeAdapter(Mensagem)


class AgenteDaConversa(_Formato):
    numero: int
    versao: int
    nome: str
    versao_atual: int | None


class Resumo(_Formato):
    id: int
    agente: AgenteDaConversa
    titulo: str
    atualizada_em: datetime
    mensagens: int
    respondendo: bool


class Conversa(_Formato):
    id: int
    agente: AgenteDaConversa
    titulo: str
    criada_em: datetime
    mensagens: list[Mensagem]


def _texto_da_mensagem(texto: str) -> str:
    texto = utf8(texto.strip())
    if not texto:
        raise PydanticCustomError("campo", "Escreva a mensagem.")
    return texto


TextoDaMensagem = Annotated[str, Field(max_length=20_000), AfterValidator(_texto_da_mensagem)]


class Nova(_Formato):
    """O que a web envia para começar uma conversa."""

    agente: Annotated[int, Field(ge=1, le=2**63 - 1)]
    texto: TextoDaMensagem


class Envio(_Formato):
    texto: TextoDaMensagem


class Ocupada(Exception):
    """A conversa não aceita mensagem agora: a resposta anterior corre ou o agente sumiu."""


class Turno(NamedTuple):
    """O que a thread recebe para gerar uma resposta: o agente na versão da conversa, o que
    veio antes da mensagem nova e a mensagem. `origem` e `autor` vão com cada artefato que o
    agente entregar no turno."""

    agente: Agente
    anteriores: list[Arquiteto | Pensando | Resposta | Falha]
    texto: str
    origem: Origem
    autor: Autor


Responder = Callable[[Turno, Callable[[Pensando], None]], Final]
"""Gera a resposta de um turno. Chama o segundo argumento a cada passo do andamento."""

META = MetaData()
CONVERSAS = Table(
    "conversas",
    META,
    Column("id", Integer, primary_key=True),
    Column("agente", Integer, nullable=False),
    Column("versao", Integer, nullable=False),
    Column("nome_do_agente", String(200), nullable=False),
    Column("titulo", String(200), nullable=False),
    Column("criada_em", DateTime(timezone=True), nullable=False),
    Column("atualizada_em", DateTime(timezone=True), nullable=False),
    sqlite_autoincrement=True,
)
MENSAGENS = Table(
    "mensagens",
    META,
    Column("conversa", Integer, ForeignKey("conversas.id"), primary_key=True),
    Column("ordem", Integer, primary_key=True),
    Column("dados", JSON, nullable=False),
)
TITULO = 80
REINICIOU = Falha(
    em=datetime(1970, 1, 1, tzinfo=UTC),
    titulo="A plataforma reiniciou antes da resposta",
    linhas=["A resposta se perdeu quando a plataforma parou. Envie a mensagem de novo."],
    uso=None,
    andamento=[],
    rastro=Rastro(),
)


def _agora() -> datetime:
    return datetime.now(UTC)


def _utc(momento: datetime) -> datetime:
    return momento if momento.tzinfo else momento.replace(tzinfo=UTC)


def _titulo(texto: str) -> str:
    linha = " ".join(texto.split())
    return linha if len(linha) <= TITULO else f"{linha[: TITULO - 1]}…"


def falha_inesperada(exc: BaseException) -> Falha:
    return Falha(
        em=_agora(),
        titulo="A plataforma falhou ao gerar a resposta",
        linhas=[f"Erro interno ({type(exc).__name__}). Envie a mensagem de novo."],
        uso=None,
        andamento=[],
        rastro=Rastro(),
    )


class Conversas:
    """As conversas no banco e as threads que geram as respostas. A trava faz a conferência de
    "não há resposta correndo" e a gravação da mensagem nova valerem juntas."""

    def __init__(self, banco: Engine, cadastros: Cadastros, responder: Responder):
        self._banco = banco
        self._cadastros = cadastros
        self._responder = responder
        self._trava = threading.Lock()
        self._encerrar_as_que_pararam()

    def listar(self) -> list[Resumo]:
        with self._banco.connect() as c:
            linhas = c.execute(
                select(CONVERSAS).order_by(CONVERSAS.c.atualizada_em.desc(), CONVERSAS.c.id.desc())
            ).all()
            contagens = dict(
                c.execute(
                    select(MENSAGENS.c.conversa, func.count()).group_by(MENSAGENS.c.conversa)
                ).all()
            )
            outra = MENSAGENS.alias("outra")
            ultima = (
                select(func.max(outra.c.ordem))
                .where(outra.c.conversa == MENSAGENS.c.conversa)
                .scalar_subquery()
            )
            ultimas = {
                conversa: LER_MENSAGEM.validate_python(dados).tipo
                for conversa, dados in c.execute(
                    select(MENSAGENS.c.conversa, MENSAGENS.c.dados).where(
                        MENSAGENS.c.ordem == ultima
                    )
                ).all()
            }
        atuais = self._versoes_atuais()
        return [
            Resumo(
                id=linha.id,
                agente=self._agente(linha, atuais),
                titulo=linha.titulo,
                atualizada_em=_utc(linha.atualizada_em),
                mensagens=contagens.get(linha.id, 0),
                respondendo=ultimas.get(linha.id) == "pensando",
            )
            for linha in linhas
        ]

    def ler(self, id_: int) -> Conversa:
        with self._banco.connect() as c:
            linha = c.execute(select(CONVERSAS).where(CONVERSAS.c.id == id_)).first()
            if linha is None:
                raise NaoExiste(f"Não achei a conversa {id_}.")
            dados = c.scalars(
                select(MENSAGENS.c.dados)
                .where(MENSAGENS.c.conversa == id_)
                .order_by(MENSAGENS.c.ordem)
            ).all()
        return Conversa(
            id=linha.id,
            agente=self._agente(linha, self._versoes_atuais()),
            titulo=linha.titulo,
            criada_em=_utc(linha.criada_em),
            mensagens=[LER_MENSAGEM.validate_python(d) for d in dados],
        )

    def comecar(self, nova: Nova) -> Conversa:
        with self._cadastros.sessao() as sessao:
            agente = sessao.ler(AGENTES, nova.agente)
        agora = _agora()
        with self._trava, self._banco.begin() as c:
            id_ = c.execute(
                insert(CONVERSAS).values(
                    agente=agente.numero,
                    versao=agente.versao,
                    nome_do_agente=agente.conteudo.nome,
                    titulo=_titulo(nova.texto),
                    criada_em=agora,
                    atualizada_em=agora,
                )
            ).inserted_primary_key[0]
            self._acrescentar(c, id_, 0, nova.texto, agora)
        turno = Turno(
            agente=agente.conteudo,
            anteriores=[],
            texto=nova.texto,
            origem=Origem(tipo="conversa", id=id_),
            autor=Autor(numero=agente.numero, versao=agente.versao, nome=agente.conteudo.nome),
        )
        self._disparar(turno, id_, 1)
        return self.ler(id_)

    def enviar(self, id_: int, envio: Envio) -> Conversa:
        with self._trava:
            conversa = self.ler(id_)
            if isinstance(conversa.mensagens[-1], Pensando):
                raise Ocupada("Espere a resposta anterior terminar.")
            agente = self._versao(conversa.agente)
            ordem = len(conversa.mensagens)
            with self._banco.begin() as c:
                self._acrescentar(c, id_, ordem, envio.texto, _agora())
        turno = Turno(
            agente=agente,
            anteriores=conversa.mensagens,
            texto=envio.texto,
            origem=Origem(tipo="conversa", id=id_),
            autor=Autor(
                numero=conversa.agente.numero, versao=conversa.agente.versao, nome=agente.nome
            ),
        )
        self._disparar(turno, id_, ordem + 1)
        return self.ler(id_)

    def _versao(self, agente: AgenteDaConversa) -> Agente:
        try:
            with self._cadastros.sessao() as sessao:
                versoes = sessao.versoes(AGENTES, agente.numero)
        except NaoExiste:
            versoes = []
        for versao in versoes:
            if versao.versao == agente.versao:
                return versao.conteudo
        raise Ocupada(
            f"O agente {agente.nome} foi excluído. A conversa fica só para leitura; "
            "comece outra com um agente que existe."
        )

    def _acrescentar(self, c, id_: int, ordem: int, texto: str, em: datetime) -> None:
        arquiteto = Arquiteto(texto=texto, em=em)
        pensando = Pensando(em=em)
        c.execute(
            insert(MENSAGENS),
            [
                {"conversa": id_, "ordem": ordem, "dados": arquiteto.model_dump(mode="json")},
                {"conversa": id_, "ordem": ordem + 1, "dados": pensando.model_dump(mode="json")},
            ],
        )
        c.execute(update(CONVERSAS).where(CONVERSAS.c.id == id_).values(atualizada_em=em))

    def _disparar(self, turno: Turno, id_: int, ordem: int) -> None:
        def gravar(mensagem: Pensando | Resposta | Falha) -> None:
            # Só uma resposta ainda em Pensando muda: um passo atrasado não apaga o final.
            with self._banco.begin() as c:
                c.execute(
                    update(MENSAGENS)
                    .where(
                        MENSAGENS.c.conversa == id_,
                        MENSAGENS.c.ordem == ordem,
                        MENSAGENS.c.dados["tipo"].as_string() == "pensando",
                    )
                    .values(dados=mensagem.model_dump(mode="json"))
                )
                c.execute(
                    update(CONVERSAS).where(CONVERSAS.c.id == id_).values(atualizada_em=_agora())
                )

        def rodar() -> None:
            try:
                final = self._responder(turno, gravar)
            except Exception as exc:
                # A thread é a fronteira: sem isto, a mensagem ficaria em Pensando para sempre.
                logger.exception("a resposta da conversa %s falhou", id_)
                final = falha_inesperada(exc)
            gravar(final)

        threading.Thread(target=rodar, name=f"conversa-{id_}", daemon=True).start()

    def _encerrar_as_que_pararam(self) -> None:
        """Uma resposta em Pensando quando a plataforma sobe é de uma thread que já morreu."""
        falha = REINICIOU.model_copy(update={"em": _agora()}).model_dump(mode="json")
        with self._banco.begin() as c:
            c.execute(
                update(MENSAGENS)
                .where(MENSAGENS.c.dados["tipo"].as_string() == "pensando")
                .values(dados=falha)
            )

    def _versoes_atuais(self) -> dict[int, int]:
        with self._cadastros.sessao() as sessao:
            return {a.numero: a.versao for a in sessao.listar(AGENTES)}

    @staticmethod
    def _agente(linha, atuais: dict[int, int]) -> AgenteDaConversa:
        return AgenteDaConversa(
            numero=linha.agente,
            versao=linha.versao,
            nome=linha.nome_do_agente,
            versao_atual=atuais.get(linha.agente),
        )
