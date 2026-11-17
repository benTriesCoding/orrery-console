"""Network: stops and service areas (requirements 5.2, FR-MAP)."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import (
    AreaGeometry,
    FleetTyped,
    InputModel,
    LocalizedText,
    RegionScoped,
)
from app.schemas.enums import AreaKind, StopCallType, StopCategory, StopStatus


class StopFields(FleetTyped):
    code: str = Field(min_length=1, max_length=20, examples=["DJ1"])
    name: LocalizedText
    direction_label: LocalizedText | None = None
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    call_type: StopCallType
    category: StopCategory
    status: StopStatus
    service_area_id: str | None = None


class Stop(StopFields, RegionScoped):
    pass


class StopIn(StopFields, InputModel):
    """Create or update a stop (FR-MAP-07)."""

    @field_validator("direction_label", mode="before")
    @classmethod
    def _no_empty_label(cls, value: object) -> object:
        """Languages left blank are dropped; no language at all is no label."""
        if isinstance(value, dict):
            value = {key: text for key, text in value.items() if str(text or "").strip()}
        return value or None


class StopUpdate(InputModel):
    """PATCH /stops/{id}: only the fields sent change (FR-MAP-07). Moving a stop sends lat
    and lng; name and direction_label replace every language at once."""

    code: str | None = Field(default=None, min_length=1, max_length=20)
    name: LocalizedText | None = None
    direction_label: LocalizedText | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    call_type: StopCallType | None = None
    category: StopCategory | None = None
    status: StopStatus | None = None
    service_area_id: str | None = None


class ServiceAreaFields(FleetTyped):
    name: LocalizedText
    kind: AreaKind
    description: str | None = Field(default=None, max_length=500)
    geometry: AreaGeometry
    visible_on_map: bool = Field(
        default=True, description="Drawn on the live map and the Service areas map (FR-MAP-01)"
    )


class ServiceArea(ServiceAreaFields, RegionScoped):
    pass


class ServiceAreaIn(ServiceAreaFields, InputModel):
    """Create or update a service area (the provider stores all fields)."""

    @field_validator("description")
    @classmethod
    def _empty_is_none(cls, value: str | None) -> str | None:
        return value or None


class ServiceAreaUpdate(InputModel):
    """PATCH /service-areas/{id}: only the fields sent change (FR-MAP-01).

    name replaces every language at once; the region's own language is required.
    """

    name: LocalizedText | None = None
    kind: AreaKind | None = None
    description: str | None = Field(default=None, max_length=500)
    geometry: AreaGeometry | None = None
    visible_on_map: bool | None = None


class AreaImportItem(BaseModel):
    """One area of an imported GeoJSON file and what the import does with it (FR-MAP-03).

    action "update": the Feature's id is an area of the region, which gets the Feature's
    values (properties the Feature leaves out keep their value). "create": a new area
    (properties left out get defaults). area_id is the stored area after a real import.
    """

    index: int = Field(ge=0, description="The Feature's place in the file, from 0")
    action: Literal["create", "update"]
    area_id: str | None = None
    area: ServiceAreaIn


class AreaImportResult(BaseModel):
    file_name: str
    created: int = Field(ge=0)
    updated: int = Field(ge=0)
    items: list[AreaImportItem]
