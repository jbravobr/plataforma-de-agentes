import threading
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from plataforma.modelo.ponte_claude import (
    PRAZO,
    Cancelamento,
    Erro,
    Evento,
    Pedido,
    executar,
    passou_do_prazo,
)

# O .env da plataforma traz a chave do LiteLLM, que venceria o login do claude no host.
FORA_DO_AMBIENTE = ("ANTHROPIC_API_KEY",)


@dataclass(frozen=True)
class TransporteLocal:
    claude: Sequence[str]
    raiz: Path
    prazo: float = PRAZO

    def __call__(self, pedido: Pedido) -> Iterator[Evento]:
        chamada = Cancelamento()
        relogio = threading.Timer(self.prazo, chamada.cancelar)
        relogio.daemon = True
        relogio.start()
        try:
            for evento in executar(self.claude, self.raiz, pedido, chamada, FORA_DO_AMBIENTE):
                if isinstance(evento, Erro) and chamada.cancelada:
                    evento = passou_do_prazo(self.prazo)
                yield evento
        finally:
            relogio.cancel()
