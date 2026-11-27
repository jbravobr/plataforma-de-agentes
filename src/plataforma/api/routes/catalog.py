from fastapi import APIRouter

from plataforma.api.deps import Context, CurrentUser
from plataforma.evaluation.types import Mandate

router = APIRouter(tags=["catálogo"])


@router.get("/mandates")
def list_mandates(_user: CurrentUser, ctx: Context) -> list[Mandate]:
    """Catálogo de Mandates lido dos YAML, inclusive os que não estão vigentes."""
    return ctx.catalog
