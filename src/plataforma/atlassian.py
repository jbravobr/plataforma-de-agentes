"""O cliente da Atlassian para a entrega: o Confluence (REST v2, e a v1 dos anexos) e o Jira
(REST v3). É a fronteira: cada resposta é conferida aqui e vira um tipo pequeno, e toda falha
vira FalhaNaAtlassian com o motivo que o arquiteto lê. O API token nunca entra num motivo: ele
sai mascarado com ***.

Formato dos dados devolvidos:
- Espaco{id, chave}: o espaço do Confluence, pela chave.
- Pagina{id, titulo, versao, url}: a página, com a URL no site da conta (não no endereço das
  chamadas, que nos testes é o servidor falso).
- PaginaDoEspaco{id, titulo}: uma página que pode ser a página-pai."""

from typing import Any, NamedTuple, TypeVar

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from plataforma.configuracoes import Atlassian

LIMITE_DO_DETALHE = 200
PAGINAS_DO_ESPACO = 250


class FalhaNaAtlassian(Exception):
    """O motivo legível de uma chamada que não deu certo. `pagina` é a página que já saiu quando
    só um anexo falhou: a próxima publicação a atualiza em vez de criar outra."""

    def __init__(self, motivo: str, pagina: Any = None):
        super().__init__(motivo)
        self.pagina = pagina


class Espaco(NamedTuple):
    id: str
    chave: str


class EspacosLidos:
    """O id de cada espaço já lido, por site e chave. A lista dos espaços que a tela pede
    substitui o que havia do site; a publicação e as páginas do espaço pegam o id daqui e só
    leem /wiki/api/v2/spaces quando a chave ainda não foi vista."""

    def __init__(self) -> None:
        self._ids: dict[str, dict[str, str]] = {}

    def lembrar(self, site: str, ids: dict[str, str], lista_inteira: bool = False) -> None:
        self._ids[site] = dict(ids) if lista_inteira else {**self._ids.get(site, {}), **ids}

    def id_(self, site: str, chave: str) -> str | None:
        return self._ids.get(site, {}).get(chave)


class Pagina(NamedTuple):
    id: str
    titulo: str
    versao: int
    url: str


class PaginaDoEspaco(NamedTuple):
    id: str
    titulo: str


class Anexo(NamedTuple):
    nome: str
    tipo: str
    dados: bytes


class _Lido(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class _EspacoV2(_Lido):
    id: str | int
    key: str


class _Espacos(_Lido):
    results: list[_EspacoV2]


class _Versao(_Lido):
    number: int


class _Links(_Lido):
    webui: str | None = None


class _PaginaV2(_Lido):
    id: str
    title: str
    version: _Versao
    links: _Links = Field(default_factory=_Links, alias="_links")


class _Paginas(_Lido):
    results: list[_PaginaV2]


class _ComentarioV3(_Lido):
    id: str


_Modelo = TypeVar("_Modelo", bound=_Lido)


def _detalhe(resposta: httpx.Response) -> str | None:
    """A frase de erro que o Confluence (v2 ou v1) ou o Jira põe no corpo."""
    try:
        corpo = resposta.json()
    except ValueError:
        return None
    if not isinstance(corpo, dict):
        return None
    erros = corpo.get("errors")
    candidatos = [
        corpo.get("message"),
        *(corpo.get("errorMessages") or []),
        *(
            [e.get("title") for e in erros if isinstance(e, dict)]
            if isinstance(erros, list)
            else []
        ),
        *(erros.values() if isinstance(erros, dict) else []),
    ]
    achado = next((c for c in candidatos if isinstance(c, str) and c.strip()), None)
    if achado is None:
        return None
    achado = " ".join(achado.split())
    return achado[:LIMITE_DO_DETALHE].rstrip(" .")


class ClienteAtlassian:
    """As poucas chamadas que a entrega faz. `endereco` é para onde elas vão: o próprio site, ou
    o Atlassian falso nos testes e na prova."""

    def __init__(self, conta: Atlassian, endereco: str, lidos: EspacosLidos | None = None):
        self._conta = conta
        self._lidos = EspacosLidos() if lidos is None else lidos
        self._http = httpx.Client(
            base_url=endereco,
            auth=(conta.email, conta.token),
            headers={"Accept": "application/json"},
            timeout=httpx.Timeout(30.0, connect=5.0),
        )

    @property
    def site(self) -> str:
        return self._conta.site

    def __enter__(self) -> "ClienteAtlassian":
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    # --- a fronteira ----------------------------------------------------------------------

    def _sem_token(self, texto: str) -> str:
        return texto.replace(self._conta.token, "***") if self._conta.token else texto

    def _falha(self, motivo: str) -> FalhaNaAtlassian:
        return FalhaNaAtlassian(self._sem_token(motivo))

    def _pedir(
        self, metodo: str, caminho: str, acao: str, aceita: tuple[int, ...] = (), **opcoes: Any
    ) -> httpx.Response:
        """A chamada, com o motivo legível de cada falha. Um status de `aceita` volta para quem
        chamou decidir (o 404 de uma página que sumiu, por exemplo)."""
        produto = "Jira" if caminho.startswith("/rest/") else "Confluence"
        try:
            resposta = self._http.request(metodo, caminho, **opcoes)
        except httpx.HTTPError as exc:
            raise self._falha(
                f"Sem conexão com {self._conta.site} ao {acao} ({type(exc).__name__}). Tente de "
                "novo."
            ) from None
        status = resposta.status_code
        if status < 300 or status in aceita:
            return resposta
        if status == 401:
            raise self._falha(
                "O Atlassian recusou o e-mail ou o API token. Confira em Configurações, Atlassian."
            )
        if status == 403:
            raise self._falha(f"A conta {self._conta.email} não tem permissão para {acao}.")
        detalhe = _detalhe(resposta)
        raise self._falha(
            f"O {produto} respondeu {status} ao {acao}" + (f": {detalhe}." if detalhe else ".")
        )

    def _ler(self, modelo: type[_Modelo], resposta: httpx.Response, acao: str) -> _Modelo:
        produto = "Jira" if resposta.request.url.path.startswith("/rest/") else "Confluence"
        try:
            return modelo.model_validate(resposta.json())
        except (ValueError, ValidationError):
            raise self._falha(
                f"O {produto} respondeu num formato que a plataforma não lê ao {acao}."
            ) from None

    def _pagina(self, lida: _PaginaV2, chave: str) -> Pagina:
        webui = lida.links.webui
        caminho = webui if webui and webui.startswith("/") else f"/spaces/{chave}/pages/{lida.id}"
        return Pagina(lida.id, lida.title, lida.version.number, f"{self._conta.site}/wiki{caminho}")

    # --- o Confluence ---------------------------------------------------------------------

    def espaco(self, chave: str) -> Espaco:
        if (lido := self._lidos.id_(self.site, chave)) is not None:
            return Espaco(lido, chave)
        acao = f"procurar o espaço {chave}"
        resposta = self._pedir("GET", "/wiki/api/v2/spaces", acao, params={"keys": chave})
        achados = [e for e in self._ler(_Espacos, resposta, acao).results if e.key == chave]
        if not achados:
            raise self._falha(
                f"O espaço {chave} não existe no Confluence, ou a conta {self._conta.email} não o "
                "enxerga."
            )
        self._lidos.lembrar(self.site, {chave: str(achados[0].id)})
        return Espaco(str(achados[0].id), chave)

    def paginas(self, chave: str) -> list[PaginaDoEspaco]:
        """As páginas do espaço que podem ser a página-pai, pelo título."""
        espaco = self.espaco(chave)
        acao = f"listar as páginas do espaço {chave}"
        resposta = self._pedir(
            "GET",
            f"/wiki/api/v2/spaces/{espaco.id}/pages",
            acao,
            params={"limit": PAGINAS_DO_ESPACO, "status": "current"},
        )
        lidas = self._ler(_Paginas, resposta, acao).results
        return sorted((PaginaDoEspaco(p.id, p.title) for p in lidas), key=lambda p: p.titulo)

    def pagina(self, id_: str, chave: str) -> Pagina | None:
        """A página pelo id; None se ela sumiu."""
        acao = f"ler a página {id_}"
        resposta = self._pedir("GET", f"/wiki/api/v2/pages/{id_}", acao, aceita=(404,))
        if resposta.status_code == 404:
            return None
        return self._pagina(self._ler(_PaginaV2, resposta, acao), chave)

    def achar_pagina(self, espaco: Espaco, titulo: str) -> Pagina | None:
        acao = f"procurar a página no espaço {espaco.chave}"
        resposta = self._pedir(
            "GET",
            "/wiki/api/v2/pages",
            acao,
            params={"space-id": espaco.id, "title": titulo, "status": "current"},
        )
        achadas = [p for p in self._ler(_Paginas, resposta, acao).results if p.title == titulo]
        return self._pagina(achadas[0], espaco.chave) if achadas else None

    def criar_pagina(self, espaco: Espaco, pai: str | None, titulo: str, corpo: str) -> Pagina:
        acao = f"criar a página no espaço {espaco.chave}"
        pedido: dict[str, Any] = {
            "spaceId": espaco.id,
            "status": "current",
            "title": titulo,
            "body": {"representation": "storage", "value": corpo},
        }
        if pai is not None:
            pedido["parentId"] = pai
        resposta = self._pedir("POST", "/wiki/api/v2/pages", acao, json=pedido)
        return self._pagina(self._ler(_PaginaV2, resposta, acao), espaco.chave)

    def atualizar_pagina(
        self, espaco: Espaco, antes: Pagina, pai: str | None, titulo: str, corpo: str
    ) -> Pagina:
        acao = f"atualizar a página {antes.id}"
        pedido: dict[str, Any] = {
            "id": antes.id,
            "status": "current",
            "title": titulo,
            "spaceId": espaco.id,
            "body": {"representation": "storage", "value": corpo},
            "version": {"number": antes.versao + 1, "message": "Entregue de novo pela plataforma."},
        }
        if pai is not None:
            pedido["parentId"] = pai
        resposta = self._pedir("PUT", f"/wiki/api/v2/pages/{antes.id}", acao, json=pedido)
        return self._pagina(self._ler(_PaginaV2, resposta, acao), espaco.chave)

    def anexar(self, pagina: str, anexo: Anexo) -> None:
        """Envia o anexo; um anexo de mesmo nome ganha uma versão nova."""
        self._pedir(
            "PUT",
            f"/wiki/rest/api/content/{pagina}/child/attachment",
            f"anexar {anexo.nome}",
            headers={"X-Atlassian-Token": "no-check"},
            files={"file": (anexo.nome, anexo.dados, anexo.tipo)},
            data={"minorEdit": "true"},
        )

    # --- o Jira ---------------------------------------------------------------------------

    def comentar(self, chave: str, adf: dict[str, Any]) -> str:
        acao = f"comentar no card {chave}"
        resposta = self._pedir(
            "POST", f"/rest/api/3/issue/{chave}/comment", acao, json={"body": adf}
        )
        return self._ler(_ComentarioV3, resposta, acao).id

    def atualizar_comentario(self, chave: str, id_: str, adf: dict[str, Any]) -> bool:
        """False se o comentário sumiu do card."""
        resposta = self._pedir(
            "PUT",
            f"/rest/api/3/issue/{chave}/comment/{id_}",
            f"atualizar o comentário no card {chave}",
            aceita=(404,),
            json={"body": adf},
        )
        return resposta.status_code != 404
