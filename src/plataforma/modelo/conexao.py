import httpx
import httpx2

LOGGABLE_CAUSES = (
    *(httpx.ConnectError, httpx.ProxyError, httpx.UnsupportedProtocol),
    *(httpx2.ConnectError, httpx2.ProxyError, httpx2.UnsupportedProtocol),
)


def origin(url: httpx.URL | httpx2.URL) -> str:
    """Esquema, host e porta, sem a credencial que a URL traga."""
    return f"{url.scheme}://{url.netloc.decode()}"


def cause_text(cause: BaseException) -> str:
    """Só LOGGABLE_CAUSES levam a mensagem; a de outros erros pode trazer a chave
    (cabeçalho inválido)."""
    detail = f": {cause}" if isinstance(cause, LOGGABLE_CAUSES) else ""
    return f"{type(cause).__name__}{detail}"
