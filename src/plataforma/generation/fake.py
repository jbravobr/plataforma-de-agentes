from plataforma.generation.figures import NO_SVGS, Svgs
from plataforma.generation.ports import Generated, Options
from plataforma.generation.types import Artifact, Attachment, GenerationContext


class NoteArtifact(Artifact):
    """Artefato mínimo do gerador fake: resume a issue e lista as páginas de onde veio."""

    KIND = "nota"
    LABEL = "Nota"
    SECTIONS = ("resumo", "contexto", "fontes")

    issue_key: str
    resumo: str
    contexto: str
    fontes: list[str]

    def sections(self) -> dict[str, str]:
        return {
            "resumo": self.resumo,
            "contexto": self.contexto,
            "fontes": "\n".join(self.fontes) or "nenhuma página ligada",
        }

    def attachments(self, svgs: Svgs = NO_SVGS) -> list[Attachment]:
        name = f"{self.issue_key}-nota.md"
        return [Attachment(name=name, media_type="text/markdown", content=self.render_text())]

    def problems(self) -> list[str]:
        return [] if self.resumo.strip() else ["resumo: vazio"]


class FakeGenerator:
    """Gerador determinístico, só local: prova o encanamento sem rede. O resumo é o título da
    issue; o contexto, a primeira linha de cada página lida (ou a descrição, sem páginas)."""

    model_alias = "fake-gerador"
    prompt_version = "gerador-fake-v1"
    artifact_type = NoteArtifact

    def generate(self, context: GenerationContext, options: Options) -> Generated:
        issue = context.issue
        lines = [
            f"{page.title}: {page.text.splitlines()[0] if page.text else ''}".strip()
            for page in context.pages
        ]
        description = issue.fields.get("description") or ""
        return Generated(
            NoteArtifact(
                issue_key=issue.issue_key,
                resumo=issue.fields.get("summary") or issue.issue_key,
                contexto="\n".join(lines) or description or "sem contexto",
                fontes=[page.url for page in context.pages],
            )
        )
