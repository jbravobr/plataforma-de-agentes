import argparse
import os
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from plataforma.app import criar_app


def main(argumentos: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="plataforma", description="Sobe a plataforma de agentes.")
    parser.add_argument("--host", default="127.0.0.1", help="endereço de escuta")
    parser.add_argument("--porta", type=int, default=8000)
    parser.add_argument(
        "--dados",
        type=Path,
        default=Path(os.environ.get("PLATAFORMA_DADOS", "dados")),
        help="pasta do banco; no contêiner, o volume /dados",
    )
    parser.add_argument(
        "--web",
        type=Path,
        default=Path(os.environ.get("PLATAFORMA_WEB", "web/dist")),
        help="pasta da web compilada",
    )
    opcoes = parser.parse_args(argumentos)
    if not (opcoes.web / "index.html").is_file():
        parser.error(f"não achei a web compilada em {opcoes.web}; rode npm --prefix web run build")
    os.umask(0o077)
    # Além de localhost e 127.0.0.1, os nomes pelos quais o operador abre a plataforma.
    hosts = [nome.strip() for nome in os.environ.get("PLATAFORMA_HOSTS", "").split(",")]
    app = criar_app(opcoes.dados, opcoes.web, hosts=[nome for nome in hosts if nome])
    uvicorn.run(app, host=opcoes.host, port=opcoes.porta)


if __name__ == "__main__":
    main()
