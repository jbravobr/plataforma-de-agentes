import argparse
import os
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from plataforma.app import criar_app
from plataforma.banco import ChaveInvalida
from plataforma.conexoes import PORTA_MCP
from plataforma.modelo.servidor_mcp import Escuta


def main(argumentos: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="plataforma", description="Sobe a plataforma de agentes.")
    parser.add_argument("--host", default="127.0.0.1", help="endereço de escuta")
    parser.add_argument("--porta", type=int, default=8000)
    parser.add_argument(
        "--porta-mcp",
        type=int,
        default=PORTA_MCP,
        help="porta do servidor das ferramentas do agente, no mesmo endereço de escuta; "
        "a ponte precisa subir com a mesma --porta-mcp",
    )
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
    if not 0 < opcoes.porta_mcp <= 65535:
        parser.error("a --porta-mcp precisa ser uma porta de 1 a 65535")
    try:
        app = criar_app(
            opcoes.dados,
            opcoes.web,
            hosts=[nome for nome in hosts if nome],
            escuta_mcp=Escuta(opcoes.host, opcoes.porta_mcp),
        )
    except ChaveInvalida as erro:
        parser.exit(2, f"plataforma: {erro}\n")
    uvicorn.run(app, host=opcoes.host, port=opcoes.porta)


if __name__ == "__main__":
    main()
