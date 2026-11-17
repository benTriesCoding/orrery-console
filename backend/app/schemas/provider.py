"""What a provider reports about itself (requirements 6.1 P-4, NFR-OBS-02)."""

from pydantic import BaseModel

from app.schemas.health import ComponentHealth


class ProviderCapabilities(BaseModel):
    """Which features the connected dispatch system supports. The UI disables the rest."""

    live_stream: bool
    trip_replay: bool
    kpis: bool
    write_operators: bool
    write_vehicles: bool
    write_drivers: bool
    write_stops: bool
    write_calls: bool
    write_schedules: bool
    write_operating_rules: bool
    write_service_areas: bool
    write_inquiries: bool
    publish_content: bool
    """Publish sends banners, spot bubbles and popups to the rider app (FR-APP-01)."""
    write_suspensions: bool
    """Service suspensions can be registered and edited (FR-ADM-02)."""
    route_paths: bool = False
    """The road path of each vehicle's planned route can be asked for (D-191); without it
    the dashboard draws straight lines between the planned stops."""


class ProviderHealth(ComponentHealth):
    """Health of the provider; `provider` is its short name, e.g. "mock"."""

    provider: str
