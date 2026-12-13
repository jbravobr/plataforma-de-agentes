import logging
import subprocess
import threading
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from plataforma.modelo.ponte_claude import (
    PRAZO,
    Cancelamento,
    Evento,
    Pedido,
    PedidoDeAgente,
    executar,
    versao_do_claude,
)
from plataforma.modelo.provedor import ErroDoProvedor

logger = logging.getLogger(__name__)

# O .env da plataforma traz a chave do LiteLLM, que venceria o login do claude no host.
FORA_DO_AMBIENTE = ("ANTHROPIC_API_KEY",)


def _avisar(linha: str) -> None:
    logger.warning("o claude terminou fora do normal", extra={"cause": linha})


@dataclass(frozen=True)
class TransporteLocal:
    claude: Sequence[str]
    raiz: Path
    prazo: float = PRAZO

    def destino(self) -> str:
        try:
            versao = versao_do_claude(self.claude)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ErroDoProvedor(
                f"{self.claude[0]} não informou a versão ({type(exc).__name__}); confira LLM_CLAUDE"
            ) from exc
        return f"claude local em {self.claude[0]}, {versao}"

    def __call__(
        self, pedido: Pedido | PedidoDeAgente, cancelamento: Cancelamento | None = None
    ) -> Iterator[Evento]:
        chamada = cancelamento or Cancelamento()
        relogio = threading.Timer(self.prazo, chamada.cancelar, (self.prazo,))
        relogio.daemon = True
        relogio.start()
        try:
            yield from executar(self.claude, self.raiz, pedido, chamada, FORA_DO_AMBIENTE, _avisar)
        finally:
            relogio.cancel()
