"""Live data: GET /live/snapshot, GET /live/routes and the WebSocket /live/ws (requirements
7.2, 7.3; R-4).

All need dashboard.view and a region in the user's scope; operator accounts see
only their own fleet. The WebSocket's own checks and message loop are in
app/live/socket.py.
"""

from fastapi import APIRouter, Depends, Query, WebSocket

from app.api.deps import get_region_scope, require_permission
from app.core.permissions import Action, CurrentUser, Module
from app.live.socket import serve_live
from app.providers.base import DispatchProvider
from app.providers.factory import get_provider
from app.schemas.live import LiveSnapshot, VehicleRoutePath
from app.schemas.query import RegionScope

router = APIRouter(prefix="/live", tags=["live"])


@router.get("/snapshot", response_model=LiveSnapshot, summary="Live state of a region")
async def get_live_snapshot(
    user: CurrentUser = Depends(require_permission(Module.DASHBOARD, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> LiveSnapshot:
    return await provider.get_live_snapshot(scope)


@router.get(
    "/routes",
    response_model=list[VehicleRoutePath],
    summary="Road paths of vehicles' planned routes",
)
async def get_route_paths(
    vehicle_id: list[str] = Query(
        default_factory=list, max_length=300, description="Vehicles to ask for (repeat)"
    ),
    user: CurrentUser = Depends(require_permission(Module.DASHBOARD, Action.VIEW)),
    scope: RegionScope = Depends(get_region_scope),
    provider: DispatchProvider = Depends(get_provider),
) -> list[VehicleRoutePath]:
    """The way each vehicle will drive from where it is now through its planned stops, as
    an encoded polyline (the Routes layer, D-191). Vehicles outside the user's scope, or not
    simulated, are left out. Capability route_paths."""
    return await provider.get_route_paths(scope, vehicle_id)


@router.websocket("/ws", name="live_ws")
async def live_ws(websocket: WebSocket) -> None:
    """Live stream (requirements 7.3). Not shown in /docs: OpenAPI cannot describe WebSockets."""
    await serve_live(websocket, get_provider())
