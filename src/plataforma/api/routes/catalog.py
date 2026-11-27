from fastapi import APIRouter

from plataforma.api.deps import Context, CurrentUser
from plataforma.evaluation.types import Mandate

router = APIRouter(tags=["catálogo"])


@router.get("/mandates")
def list_mandates(_user: CurrentUser, ctx: Context) -> list[Mandate]:
    """Mandates aprovados e vigentes hoje, uma versão por id."""
    return ctx.catalog.active(ctx.clock().date())
