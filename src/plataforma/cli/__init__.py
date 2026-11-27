import typer

app = typer.Typer(
    no_args_is_help=True,
    help="Plataforma de agentes: avaliação de issues e gabaritos.",
)


@app.callback()
def main() -> None:
    """Plataforma de agentes."""
