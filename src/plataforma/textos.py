"""O texto livre que vem do modelo, validado na entrada dos artefatos."""

from pydantic import AfterValidator, BaseModel, ConfigDict

from plataforma.configuracoes import utf8


class Formato(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


def _tamanho(texto: str, maximo: int) -> str:
    if len(texto) > maximo:
        raise ValueError(f"use até {maximo} caracteres")
    return texto


def linha(maximo: int) -> AfterValidator:
    """Uma linha só, sem espaços repetidos e não vazia."""

    def validar(texto: str) -> str:
        texto = utf8(" ".join(texto.split()))
        if not texto:
            raise ValueError("escreva o texto, ele não pode ficar vazio")
        return _tamanho(texto, maximo)

    return AfterValidator(validar)


def opcional(maximo: int) -> AfterValidator:
    """Uma linha só, ou None; o texto vazio vira None."""

    def validar(texto: str | None) -> str | None:
        texto = utf8(" ".join((texto or "").split()))
        return _tamanho(texto, maximo) or None

    return AfterValidator(validar)


def paragrafos(maximo: int) -> AfterValidator:
    """Texto com parágrafos: guarda as quebras de linha, tira os espaços das pontas."""

    def validar(texto: str) -> str:
        linhas = [" ".join(parte.split()) for parte in utf8(texto).splitlines()]
        texto = "\n".join(linhas).strip()
        while "\n\n\n" in texto:
            texto = texto.replace("\n\n\n", "\n\n")
        if not texto:
            raise ValueError("escreva o texto, ele não pode ficar vazio")
        return _tamanho(texto, maximo)

    return AfterValidator(validar)
