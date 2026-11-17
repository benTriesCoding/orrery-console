"""Fleet: operators, vehicles and drivers (requirements 5.2, FR-FLEET)."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_core import PydanticCustomError

from app.schemas.common import (
    FleetTyped,
    InputModel,
    Phone,
    RegionScoped,
    ShortText,
    UtcDatetime,
)
from app.schemas.enums import FuelEfficiencyUnit, FuelType, VehicleStatus

MIN_MODEL_YEAR = 1990


# ---------------------------------------------------------------- operators


class OperatorFields(FleetTyped):
    name: ShortText
    address: str = Field(max_length=300)
    phone: Phone
    business_reg_no: str = Field(max_length=40)
    license_file_url: str | None = None


class Operator(OperatorFields, RegionScoped):
    registered_at: UtcDatetime
    is_active: bool = True


class OperatorIn(OperatorFields, InputModel):
    """Create or update an operator (provider input). The region comes from the request's scope.

    license_file_url is set by the API after an upload (PUT /operators/{id}/license), never
    taken from a request body: POST and PATCH use OperatorDetails and OperatorUpdate.
    """


class OperatorDetails(FleetTyped, InputModel):
    """POST /operators: the operator's own details (the licence file is uploaded separately)."""

    name: ShortText
    address: str = Field(max_length=300)
    phone: Phone
    business_reg_no: str = Field(max_length=40)


class OperatorUpdate(BaseModel):
    """PATCH /operators/{id}: only the fields to change. The API merges them into the stored
    operator and checks the result as OperatorDetails, so the rules are the same as on create.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = None
    address: str | None = None
    phone: str | None = None
    business_reg_no: str | None = None


# ---------------------------------------------------------------- vehicles


class VehicleFields(FleetTyped):
    operator_id: str
    display_name: str = Field(min_length=1, max_length=20, examples=["DJ01"])
    plate_number: str = Field(min_length=1, max_length=20)
    model: ShortText
    model_year: int = Field(ge=MIN_MODEL_YEAR)
    capacity: int = Field(ge=1, le=60, description="Seats")
    wheelchair_spaces: int = Field(default=0, ge=0, le=10)
    fuel_type: FuelType
    fuel_efficiency: float = Field(gt=0)
    fuel_efficiency_unit: FuelEfficiencyUnit


class Vehicle(VehicleFields, RegionScoped):
    status: VehicleStatus = VehicleStatus.ACTIVE
    registered_at: UtcDatetime


class VehicleIn(VehicleFields, InputModel):
    """Create or update a vehicle. Status changes use set_vehicle_status instead (FR-FLEET-04).

    Plate uniqueness and the region's plate pattern are checked by the provider,
    because they need data this schema cannot see.
    """

    @field_validator("model_year")
    @classmethod
    def _not_after_next_year(cls, value: int) -> int:
        latest = datetime.now(UTC).year + 1
        if value > latest:
            # A code + params the UI translates (NFR-I18N-08), like Pydantic's own errors.
            raise PydanticCustomError(
                "model_year_max", "Model year cannot be later than {max}", {"max": latest}
            )
        return value


class VehicleUpdate(BaseModel):
    """PATCH /vehicles/{id}: only the fields to change. The API merges them into the stored
    vehicle and checks the result as a VehicleIn, so the rules are the same as on create.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    operator_id: str | None = None
    display_name: str | None = None
    plate_number: str | None = None
    model: str | None = None
    model_year: int | None = None
    capacity: int | None = None
    wheelchair_spaces: int | None = None
    fuel_type: FuelType | None = None
    fuel_efficiency: float | None = None
    fuel_efficiency_unit: FuelEfficiencyUnit | None = None


class VehicleStatusIn(InputModel):
    """POST /vehicles/{id}/status: activate, send to maintenance or deactivate (FR-FLEET-04)."""

    status: VehicleStatus


# ---------------------------------------------------------------- drivers


class DriverFields(FleetTyped):
    operator_id: str
    name: ShortText
    phone: Phone
    default_vehicle_id: str | None = None


class Driver(DriverFields, RegionScoped):
    is_active: bool = True
    registered_at: UtcDatetime


class DriverIn(DriverFields, InputModel):
    """Create or update a driver (POST /drivers and the provider input).

    The provider checks that the operator and the default vehicle exist in the region and
    that the vehicle belongs to the driver's operator (codes unknown_operator, unknown_vehicle).
    """

    is_active: bool = True


class DriverUpdate(BaseModel):
    """PATCH /drivers/{id}: only the fields to change (is_active false = deactivate,
    FR-FLEET-11; default_vehicle_id null = no default vehicle). The API merges them into the
    stored driver and checks the result as a DriverIn.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    operator_id: str | None = None
    name: str | None = None
    phone: str | None = None
    default_vehicle_id: str | None = None
    is_active: bool | None = None
