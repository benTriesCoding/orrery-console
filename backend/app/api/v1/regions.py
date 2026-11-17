"""GET /regions: the regions the logged-in user may work in (requirements 7.2, FR-SHELL-03).

Admins get every region; everyone else gets the regions on their account. The
header's region switcher is filled from this list. Data comes through the
provider (C-5).
"""

from fastapi import APIRouter, Depends

from app.api.deps import get_listing_scope
from app.providers.base import DispatchProvider
from app.providers.factory import get_provider
from app.schemas.query import RegionScope
from app.schemas.region import Region

router = APIRouter(prefix="/regions", tags=["regions"])


@router.get("", response_model=list[Region], summary="Regions you may use")
async def list_regions(
    scope: RegionScope = Depends(get_listing_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> list[Region]:
    return await provider.list_regions(scope)
