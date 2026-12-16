"""O formato das configurações da instalação e as regras de cada campo.

O acesso ao modelo é uma união discriminada pelo `modo`: Headless{url_da_ponte, token} ou
Gateway{url, chave, formato, modelos}. A conta da Atlassian é Atlassian{site, email, token}.
A web envia o mesmo formato com o segredo opcional (None mantém o guardado) e recebe o formato
"visto", que diz só se o segredo está guardado."""

import re
from typing import Annotated, Literal

import httpx2
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, TypeAdapter
from pydantic_core import PydanticCustomError

from plataforma.modelo.gateway import chave_do_gateway, url_do_gateway
from plataforma.modelo.tipos import ConfigError


def _invalido(mensagem: str) -> PydanticCustomError:
    return PydanticCustomError("campo", mensagem)


CARACTERE_INVALIDO = "Este texto tem um caractere inválido."


def utf8(texto: str) -> str:
    """O JSON aceita um surrogate solto ("\\ud800"), que o UTF-8 não codifica. Gravado, ele
    derrubaria toda leitura do cadastro; por isso o texto livre o recusa na entrada."""
    try:
        texto.encode("utf-8")
    except UnicodeEncodeError:
        raise _invalido(CARACTERE_INVALIDO) from None
    return texto


def _da_regra(regra):
    """Reusa uma regra do gateway, que levanta ConfigError, como validador de campo."""

    def validar(texto: str) -> str:
        try:
            return regra(texto)
        except ConfigError as exc:
            frase = str(exc)
            raise _invalido(f"{frase[0].upper()}{frase[1:]}.") from exc

    return validar


def _preenchido(mensagem: str):
    def validar(texto: str) -> str:
        texto = texto.strip()
        if not texto:
            raise _invalido(mensagem)
        return texto

    return validar


def _segredo(mensagem: str):
    def validar(texto: str) -> str:
        texto = _preenchido(mensagem)(texto)
        if not (texto.isascii() and texto.isprintable()):
            raise _invalido("Tem um caractere que não vai num cabeçalho HTTP. Cole de novo.")
        return texto

    return validar


def _url_da_ponte(texto: str) -> str:
    texto = texto.strip().rstrip("/")
    try:
        url = httpx2.URL(texto)
    except httpx2.InvalidURL:
        url = httpx2.URL("")
    so_host = url.host and not url.userinfo and url.path in ("", "/")
    if url.scheme not in ("http", "https") or not so_host:
        raise _invalido(
            "Use o endereço que a ponte imprimiu, só com host e porta, como "
            "http://192.168.80.1:8765."
        )
    return texto


SITE = re.compile(r"https://([a-z0-9][a-z0-9-]*)\.atlassian\.net/?", re.IGNORECASE)
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _site(texto: str) -> str:
    if (achado := SITE.fullmatch(texto.strip())) is None:
        raise _invalido("O site precisa ser https://<nome>.atlassian.net.")
    return f"https://{achado.group(1).lower()}.atlassian.net"


def _email(texto: str) -> str:
    if EMAIL.fullmatch(texto.strip()) is None:
        raise _invalido("Informe o e-mail da sua conta Atlassian, como ana@empresa.com.")
    return texto.strip()


def _nome_de_modelo(texto: str) -> str:
    texto = _preenchido("Informe o nome deste nível no gateway.")(texto)
    if any(c.isspace() for c in texto):
        raise _invalido("O nome do modelo não tem espaço.")
    return texto


UrlDaPonte = Annotated[str, AfterValidator(utf8), AfterValidator(_url_da_ponte)]
COLE_O_TOKEN = "Cole o token que a ponte imprimiu ao subir."
TokenDaPonte = Annotated[str, AfterValidator(utf8), AfterValidator(_segredo(COLE_O_TOKEN))]
UrlDoGateway = Annotated[str, AfterValidator(utf8), AfterValidator(_da_regra(url_do_gateway))]
ChaveDoGateway = Annotated[str, AfterValidator(utf8), AfterValidator(_da_regra(chave_do_gateway))]
NomeDeModelo = Annotated[str, AfterValidator(utf8), AfterValidator(_nome_de_modelo)]
Site = Annotated[str, AfterValidator(utf8), AfterValidator(_site)]
Email = Annotated[str, AfterValidator(utf8), AfterValidator(_email)]
TokenAtlassian = Annotated[
    str,
    AfterValidator(utf8),
    AfterValidator(_segredo("Cole o API token criado em id.atlassian.com.")),
]
Formato = Literal["anthropic", "openai"]


class _Formato(BaseModel):
    # O erro de validação não repete o valor recebido, que pode ser um segredo.
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class Modelos(_Formato):
    rapido: NomeDeModelo
    padrao: NomeDeModelo
    forte: NomeDeModelo


class Headless(_Formato):
    modo: Literal["headless"] = "headless"
    url_da_ponte: UrlDaPonte
    token: TokenDaPonte


class Gateway(_Formato):
    modo: Literal["gateway"] = "gateway"
    url: UrlDoGateway
    chave: ChaveDoGateway
    formato: Formato
    modelos: Modelos


AcessoAoModelo = Annotated[Headless | Gateway, Field(discriminator="modo")]


class Atlassian(_Formato):
    site: Site
    email: Email
    token: TokenAtlassian


# O que a web envia: o segredo None mantém o guardado.


class HeadlessEnviado(_Formato):
    modo: Literal["headless"]
    url_da_ponte: UrlDaPonte
    token: TokenDaPonte | None = None


class GatewayEnviado(_Formato):
    modo: Literal["gateway"]
    url: UrlDoGateway
    chave: ChaveDoGateway | None = None
    formato: Formato
    modelos: Modelos


ModeloEnviado = Annotated[HeadlessEnviado | GatewayEnviado, Field(discriminator="modo")]


class AtlassianEnviado(_Formato):
    site: Site
    email: Email
    token: TokenAtlassian | None = None


# O que a web recebe: o segredo nunca volta, só se está guardado.


class HeadlessVisto(_Formato):
    modo: Literal["headless"] = "headless"
    url_da_ponte: str
    token_guardado: bool


class GatewayVisto(_Formato):
    modo: Literal["gateway"] = "gateway"
    url: str
    chave_guardada: bool
    formato: Formato
    modelos: Modelos


ModeloVisto = Annotated[HeadlessVisto | GatewayVisto, Field(discriminator="modo")]


class AtlassianVisto(_Formato):
    site: str
    email: str
    token_guardado: bool


class CamposInvalidos(Exception):
    def __init__(self, campos: dict[str, str]):
        super().__init__(campos)
        self.campos = campos


def _guardado(
    enviado: str | None,
    guardado: tuple[str, str] | None,
    destino: str,
    campo: str,
    pedir: str,
    mudou: str,
) -> str:
    """O segredo enviado ou o guardado. O guardado vai junto do endereço em que foi guardado e só
    serve para o mesmo endereço: com outro, a plataforma pede o segredo de novo e não chama nada."""
    if enviado is not None:
        return enviado
    if guardado is None:
        raise CamposInvalidos({campo: pedir})
    segredo, guardado_em = guardado
    if guardado_em.rstrip("/") != destino.rstrip("/"):
        raise CamposInvalidos({campo: mudou})
    return segredo


def completar_modelo(
    enviado: HeadlessEnviado | GatewayEnviado, guardado: Headless | Gateway | None
) -> Headless | Gateway:
    if isinstance(enviado, HeadlessEnviado):
        token = _guardado(
            enviado.token,
            (guardado.token, guardado.url_da_ponte) if isinstance(guardado, Headless) else None,
            enviado.url_da_ponte,
            "token",
            COLE_O_TOKEN,
            "A URL da ponte mudou. Cole o token de novo: o guardado só vai para a URL antiga.",
        )
        return Headless(url_da_ponte=enviado.url_da_ponte, token=token)
    chave = _guardado(
        enviado.chave,
        (guardado.chave, guardado.url) if isinstance(guardado, Gateway) else None,
        enviado.url,
        "chave",
        "Informe a chave do gateway.",
        "A URL do gateway mudou. Informe a chave de novo: a guardada só vai para a URL antiga.",
    )
    return Gateway(url=enviado.url, chave=chave, formato=enviado.formato, modelos=enviado.modelos)


def completar_atlassian(enviado: AtlassianEnviado, guardado: Atlassian | None) -> Atlassian:
    token = _guardado(
        enviado.token,
        (guardado.token, guardado.site) if guardado is not None else None,
        enviado.site,
        "token",
        "Cole o API token criado em id.atlassian.com.",
        "O site mudou. Cole o API token de novo: o guardado só vai para o site antigo.",
    )
    return Atlassian(site=enviado.site, email=enviado.email, token=token)


def ver_modelo(acesso: Headless | Gateway | None) -> HeadlessVisto | GatewayVisto | None:
    match acesso:
        case Headless():
            return HeadlessVisto(url_da_ponte=acesso.url_da_ponte, token_guardado=True)
        case Gateway():
            return GatewayVisto(
                url=acesso.url, chave_guardada=True, formato=acesso.formato, modelos=acesso.modelos
            )
    return None


def ver_atlassian(conta: Atlassian | None) -> AtlassianVisto | None:
    if conta is None:
        return None
    return AtlassianVisto(site=conta.site, email=conta.email, token_guardado=True)


LER_MODELO: TypeAdapter[Headless | Gateway] = TypeAdapter(
    AcessoAoModelo, config=ConfigDict(hide_input_in_errors=True)
)
LER_ATLASSIAN: TypeAdapter[Atlassian] = TypeAdapter(Atlassian)
