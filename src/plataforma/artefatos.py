"""Os artefatos que os agentes entregam, com as versões e os arquivos de cada versão.

Formato dos dados (o modelo valida o conteúdo na entrega; aqui ele já chega tipado):
- Artefato{id, tipo, origem: Origem{tipo conversa|execucao, id}, criado_em, versoes}. A origem diz
  onde o artefato nasceu. A conversa grava pela origem conversa; a execução da U5 grava pelo
  mesmo caminho, com a origem execucao.
- Versao{versao, em, nota, autor: Autor{numero, versao, nome}, titulo, conteudo, arquivos}. O
  conteúdo é a união pelo tipo: Adr | Curadoria | Fluxo | C4 | Sequencia. Entregar de novo o
  mesmo artefato grava a versão seguinte; a nota diz o ajuste que a pediu.
- Arquivo{formato md|mmd|drawio|png, nome, texto, pronto}: os de texto saem do conteúdo na
  leitura e nunca são guardados. O PNG nasce no navegador, que desenha o Mermaid; ele fica
  guardado com o hash do Mermaid de que nasceu, e só vale enquanto o Mermaid for o mesmo.

O que muda de um tipo para outro fica no registro ESPECIES."""

import hashlib
import re
import struct
import threading
import unicodedata
from datetime import UTC, datetime
from typing import Annotated, Literal, NamedTuple, TypeAlias

from pydantic import BaseModel, Field, TypeAdapter
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Engine,
    ForeignKey,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    func,
    insert,
    select,
    update,
)

from plataforma.cadastros import Artefato as TipoDeArtefato
from plataforma.cadastros import NaoExiste
from plataforma.diagramas import C4, Fluxo, Sequencia, para_drawio, para_mermaid
from plataforma.documentos import Adr, Curadoria, markdown
from plataforma.textos import Formato

Conteudo: TypeAlias = Annotated[
    Adr | Curadoria | Fluxo | C4 | Sequencia, Field(discriminator="tipo")
]
LER_CONTEUDO: TypeAdapter[Adr | Curadoria | Fluxo | C4 | Sequencia] = TypeAdapter(Conteudo)
FormatoDoArquivo = Literal["md", "mmd", "drawio", "png"]


class Especie(NamedTuple):
    """Um tipo de artefato: o nome nas frases, o modelo do conteúdo, a ferramenta que o agente
    usa para entregá-lo e os arquivos que ele dá."""

    nome: str
    modelo: type[BaseModel]
    ferramenta: str
    descricao: str
    formatos: tuple[FormatoDoArquivo, ...]


DIAGRAMA = ("mmd", "drawio", "png")
NAO_ESCREVA = (
    "Descreva o diagrama pelos campos: a plataforma gera o Mermaid, o draw.io e o PNG. Os ids "
    "ligam as partes; o rótulo é o texto que aparece."
)
ESPECIES: dict[TipoDeArtefato, Especie] = {
    "adr": Especie(
        "ADR",
        Adr,
        "entregar_adr",
        "Entrega o ADR como registro da atividade: contexto do card, direcionamentos do "
        "arquiteto, decisões com o porquê, suposições com crítica, perguntas e respostas, "
        "pendências e consequências. A plataforma valida, grava e mostra ao arquiteto.",
        ("md",),
    ),
    "curadoria": Especie(
        "relatório de curadoria",
        Curadoria,
        "entregar_curadoria",
        "Entrega o relatório de curadoria do card: o que ele pede, os critérios de aceite com a "
        "avaliação, as lacunas, os mandates que se aplicam, as suposições e as perguntas.",
        ("md",),
    ),
    "fluxo": Especie(
        "diagrama de fluxo",
        Fluxo,
        "entregar_diagrama_fluxo",
        f"Entrega um diagrama de fluxo: nós, ligações e fronteiras. {NAO_ESCREVA}",
        DIAGRAMA,
    ),
    "c4": Especie(
        "diagrama C4",
        C4,
        "entregar_diagrama_c4",
        "Entrega um diagrama C4 de contêiner: pessoas, sistemas, contêineres, bancos e filas, as "
        f"relações e as fronteiras. {NAO_ESCREVA}",
        DIAGRAMA,
    ),
    "sequencia": Especie(
        "diagrama de sequência",
        Sequencia,
        "entregar_diagrama_sequencia",
        "Entrega um diagrama de sequência: os participantes e as mensagens em ordem, com blocos "
        f"alt, opt, loop e par. {NAO_ESCREVA}",
        DIAGRAMA,
    ),
}
ORIGENS = {"conversa": "conversa", "execucao": "execução"}
MIDIAS: dict[FormatoDoArquivo, str] = {
    "md": "text/markdown; charset=utf-8",
    "mmd": "text/plain; charset=utf-8",
    "drawio": "application/vnd.jgraph.mxfile",
    "png": "image/png",
}


class Origem(Formato):
    tipo: Literal["conversa", "execucao"]
    id: int


class Autor(Formato):
    """O agente que entregou a versão, na versão do cadastro que ele tinha."""

    numero: int
    versao: int
    nome: str


class Entregue(Formato):
    """O que a entrega devolve e o rastro da conversa guarda."""

    id: int
    versao: int
    tipo: TipoDeArtefato
    titulo: str


class Arquivo(Formato):
    formato: FormatoDoArquivo
    nome: str
    texto: str | None
    pronto: bool


class Versao(Formato):
    versao: int
    em: datetime
    nota: str
    autor: Autor
    titulo: str
    conteudo: Conteudo
    arquivos: list[Arquivo]


class Artefato(Formato):
    id: int
    tipo: TipoDeArtefato
    origem: Origem
    criado_em: datetime
    versoes: list[Versao]


class Atual(NamedTuple):
    """A versão mais nova de um artefato, como o agente a recebe na mensagem."""

    id: int
    versao: int
    conteudo: Adr | Curadoria | Fluxo | C4 | Sequencia


class Recusado(Exception):
    """A entrega não pode virar a versão pedida; a frase vai de volta ao agente."""


class PngRecusado(Exception):
    pass


META = MetaData()
ARTEFATOS = Table(
    "artefatos",
    META,
    Column("id", Integer, primary_key=True),
    Column("tipo", String(20), nullable=False),
    Column("origem_tipo", String(20), nullable=False),
    Column("origem_id", Integer, nullable=False),
    Column("criado_em", DateTime(timezone=True), nullable=False),
    sqlite_autoincrement=True,
)
VERSOES = Table(
    "versoes_de_artefatos",
    META,
    Column("artefato", Integer, ForeignKey("artefatos.id"), primary_key=True),
    Column("versao", Integer, primary_key=True),
    Column("em", DateTime(timezone=True), nullable=False),
    Column("nota", String(500), nullable=False),
    Column("autor", JSON, nullable=False),
    Column("conteudo", JSON, nullable=False),
    Column("png", LargeBinary),
    Column("png_de", String(64)),
)

ASSINATURA_DO_PNG = b"\x89PNG\r\n\x1a\n"
FIM_DO_PNG = b"\x00\x00\x00\x00IEND\xaeB`\x82"
LIMITE_DO_PNG = 8 * 1024 * 1024
LADO_DO_PNG = 20_000


def conferir_png(dados: bytes) -> None:
    """O PNG que o navegador manda: assinatura, cabeçalho IHDR, fim IEND e um tamanho sensato."""
    if len(dados) > LIMITE_DO_PNG:
        raise PngRecusado("O PNG passa de 8 MB.")
    if not (
        dados.startswith(ASSINATURA_DO_PNG)
        and dados[12:16] == b"IHDR"
        and dados.endswith(FIM_DO_PNG)
    ):
        raise PngRecusado("O arquivo enviado não é um PNG.")
    largura, altura = struct.unpack(">II", dados[16:24])
    if not (0 < largura <= LADO_DO_PNG and 0 < altura <= LADO_DO_PNG):
        raise PngRecusado(f"O PNG tem {largura} por {altura} pixels, fora do limite.")


def _hash(texto: str) -> str:
    return hashlib.sha256(texto.encode()).hexdigest()


def _slug(titulo: str) -> str:
    ascii_ = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-")
    return slug[:60].strip("-") or "artefato"


def textos(conteudo: Adr | Curadoria | Fluxo | C4 | Sequencia, versao: int) -> dict[str, str]:
    """Os arquivos de texto de uma versão, gerados do conteúdo."""
    if isinstance(conteudo, Adr | Curadoria):
        return {"md": markdown(conteudo, versao)}
    return {"mmd": para_mermaid(conteudo), "drawio": para_drawio(conteudo)}


def _agora() -> datetime:
    return datetime.now(UTC)


def _utc(momento: datetime) -> datetime:
    return momento if momento.tzinfo else momento.replace(tzinfo=UTC)


class Artefatos:
    """Os artefatos no banco. A trava faz a leitura do último número de versão e a gravação da
    seguinte valerem juntas."""

    def __init__(self, banco: Engine):
        self._banco = banco
        self._trava = threading.Lock()

    def entregar(
        self,
        origem: Origem,
        autor: Autor,
        conteudo: Adr | Curadoria | Fluxo | C4 | Sequencia,
        substitui: int | None,
        nota: str = "",
    ) -> Entregue:
        """Grava o conteúdo como artefato novo ou, com `substitui`, como a versão seguinte
        daquele artefato. Recusa substituir um artefato de outra origem ou de outro tipo."""
        agora = _agora()
        with self._trava, self._banco.begin() as c:
            if substitui is None:
                id_ = c.execute(
                    insert(ARTEFATOS).values(
                        tipo=conteudo.tipo,
                        origem_tipo=origem.tipo,
                        origem_id=origem.id,
                        criado_em=agora,
                    )
                ).inserted_primary_key[0]
                versao = 1
            else:
                linha = c.execute(select(ARTEFATOS).where(ARTEFATOS.c.id == substitui)).first()
                if linha is None or (linha.origem_tipo, linha.origem_id) != (
                    origem.tipo,
                    origem.id,
                ):
                    raise Recusado(
                        f"Não há artefato {substitui} nesta {ORIGENS[origem.tipo]}. "
                        "Use o número de um artefato da lista artefatos, ou null para um novo."
                    )
                if linha.tipo != conteudo.tipo:
                    raise Recusado(
                        f"O artefato {substitui} é um {ESPECIES[linha.tipo].nome}. Entregue um "
                        f"{ESPECIES[linha.tipo].nome} para substituí-lo, ou use null para um "
                        f"{ESPECIES[conteudo.tipo].nome} novo."
                    )
                id_ = substitui
                versao = 1 + c.scalar(
                    select(func.max(VERSOES.c.versao)).where(VERSOES.c.artefato == id_)
                )
            c.execute(
                insert(VERSOES).values(
                    artefato=id_,
                    versao=versao,
                    em=agora,
                    nota=nota,
                    autor=autor.model_dump(mode="json"),
                    conteudo=conteudo.model_dump(mode="json"),
                )
            )
        return Entregue(id=id_, versao=versao, tipo=conteudo.tipo, titulo=conteudo.titulo)

    def ler(self, id_: int) -> Artefato:
        with self._banco.connect() as c:
            linha = c.execute(select(ARTEFATOS).where(ARTEFATOS.c.id == id_)).first()
            if linha is None:
                raise NaoExiste(f"Não achei o artefato {id_}.")
            versoes = c.execute(
                select(
                    VERSOES.c.versao,
                    VERSOES.c.em,
                    VERSOES.c.nota,
                    VERSOES.c.autor,
                    VERSOES.c.conteudo,
                    VERSOES.c.png_de,
                )
                .where(VERSOES.c.artefato == id_)
                .order_by(VERSOES.c.versao)
            ).all()
        return Artefato(
            id=linha.id,
            tipo=linha.tipo,
            origem=Origem(tipo=linha.origem_tipo, id=linha.origem_id),
            criado_em=_utc(linha.criado_em),
            versoes=[self._versao(linha.tipo, v) for v in versoes],
        )

    def atuais(self, origem: Origem) -> list[Atual]:
        """A versão mais nova de cada artefato da origem, do mais antigo ao mais novo."""
        ultima = (
            select(VERSOES.c.artefato, func.max(VERSOES.c.versao).label("versao"))
            .group_by(VERSOES.c.artefato)
            .subquery()
        )
        with self._banco.connect() as c:
            linhas = c.execute(
                select(ARTEFATOS.c.id, VERSOES.c.versao, VERSOES.c.conteudo)
                .join(ultima, ultima.c.artefato == ARTEFATOS.c.id)
                .join(
                    VERSOES,
                    (VERSOES.c.artefato == ARTEFATOS.c.id) & (VERSOES.c.versao == ultima.c.versao),
                )
                .where(ARTEFATOS.c.origem_tipo == origem.tipo, ARTEFATOS.c.origem_id == origem.id)
                .order_by(ARTEFATOS.c.id)
            ).all()
        return [Atual(i, v, LER_CONTEUDO.validate_python(dados)) for i, v, dados in linhas]

    def da_origem(self, origem: Origem) -> list[Artefato]:
        """Os artefatos da origem, com as versões, do mais antigo ao mais novo."""
        with self._banco.connect() as c:
            ids = c.scalars(
                select(ARTEFATOS.c.id)
                .where(ARTEFATOS.c.origem_tipo == origem.tipo, ARTEFATOS.c.origem_id == origem.id)
                .order_by(ARTEFATOS.c.id)
            ).all()
        return [self.ler(id_) for id_ in ids]

    def arquivo(self, id_: int, versao: int, formato: FormatoDoArquivo) -> tuple[str, bytes]:
        """O nome e os bytes de um arquivo para baixar."""
        artefato = self.ler(id_)
        vista = next((v for v in artefato.versoes if v.versao == versao), None)
        if vista is None:
            raise NaoExiste(f"O artefato {id_} não tem a versão {versao}.")
        arquivo = next((a for a in vista.arquivos if a.formato == formato), None)
        if arquivo is None:
            raise NaoExiste(f"O {ESPECIES[artefato.tipo].nome} não tem arquivo .{formato}.")
        if arquivo.texto is not None:
            return arquivo.nome, arquivo.texto.encode()
        if not arquivo.pronto:
            raise NaoExiste(
                "O PNG ainda não foi gerado. Abra o diagrama na tela: o navegador o desenha."
            )
        with self._banco.connect() as c:
            dados = c.scalar(
                select(VERSOES.c.png).where(VERSOES.c.artefato == id_, VERSOES.c.versao == versao)
            )
        return arquivo.nome, dados

    def guardar_png(self, id_: int, versao: int, dados: bytes) -> None:
        conferir_png(dados)
        artefato = self.ler(id_)
        vista = next((v for v in artefato.versoes if v.versao == versao), None)
        if vista is None:
            raise NaoExiste(f"O artefato {id_} não tem a versão {versao}.")
        mermaid = next((a.texto for a in vista.arquivos if a.formato == "mmd"), None)
        if mermaid is None:
            raise NaoExiste(f"O {ESPECIES[artefato.tipo].nome} não tem PNG.")
        with self._banco.begin() as c:
            c.execute(
                update(VERSOES)
                .where(VERSOES.c.artefato == id_, VERSOES.c.versao == versao)
                .values(png=dados, png_de=_hash(mermaid))
            )

    @staticmethod
    def _versao(tipo: TipoDeArtefato, linha) -> Versao:
        conteudo = LER_CONTEUDO.validate_python(linha.conteudo)
        gerados = textos(conteudo, linha.versao)
        base = f"{_slug(conteudo.titulo)}-{tipo}-v{linha.versao}"
        arquivos = [
            Arquivo(
                formato=formato,
                nome=f"{base}.{formato}",
                texto=gerados.get(formato),
                pronto=formato != "png" or linha.png_de == _hash(gerados["mmd"]),
            )
            for formato in ESPECIES[tipo].formatos
        ]
        return Versao(
            versao=linha.versao,
            em=_utc(linha.em),
            nota=linha.nota,
            autor=Autor.model_validate(linha.autor),
            titulo=conteudo.titulo,
            conteudo=conteudo,
            arquivos=arquivos,
        )
