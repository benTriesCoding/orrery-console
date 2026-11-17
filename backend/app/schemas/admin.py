"""Administration: scheduled changes and service suspensions (requirements 5.2; UI in M2)."""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import InputModel, RegionScoped, ServiceTime, UtcDatetime, Weekday
from app.schemas.enums import (
    ScheduleBlockKind,
    ScheduledChangeStatus,
    ScheduledChangeType,
    SuspensionInactiveType,
    SuspensionScopeType,
    SuspensionStatus,
)
from app.schemas.network import AreaImportItem
from app.schemas.problem import FieldError


class ChangeSummary(BaseModel):
    """What a scheduled change holds, for lists: a schedule's operator, blocks and vehicles;
    a service-area file's new and changed areas."""

    operator_id: str | None = None
    operator_name: str | None = None
    blocks: int | None = None
    vehicles: int | None = None
    areas_created: int | None = None
    areas_updated: int | None = None


class ScheduledChange(RegionScoped):
    """A file whose content the console applies at apply_at (FR-ADM-01, FR-OPS-04).

    status: scheduled until apply_at, then applied (applied_at set) or failed (failure is a
    field-error code saying why, e.g. unknown_vehicle). created_by is the console user who
    registered it; created_by_name their display name.
    """

    change_type: ScheduledChangeType
    file_name: str = Field(max_length=200)
    apply_at: UtcDatetime
    reason: str = Field(max_length=500)
    status: ScheduledChangeStatus = ScheduledChangeStatus.SCHEDULED
    created_by: str | None = None
    created_by_name: str | None = None
    applied_at: UtcDatetime | None = None
    failure: str | None = None
    summary: ChangeSummary = Field(default_factory=ChangeSummary)


class SchedulePreviewBlock(BaseModel):
    """One block of an uploaded schedule file, as it would be stored (row: its Excel row)."""

    row: int
    vehicle_id: str
    vehicle_name: str
    weekday: Weekday
    start_time: ServiceTime
    end_time: ServiceTime
    kind: ScheduleBlockKind


class SchedulePreview(BaseModel):
    """An uploaded schedule file, checked (POST /schedules/check, FR-OPS-04)."""

    file_name: str
    operator_id: str
    vehicles: int = Field(ge=0, description="How many vehicles have blocks")
    blocks: list[SchedulePreviewBlock]


class ScheduledChangeDetail(ScheduledChange):
    """One change with what it holds (GET /scheduled-changes/{id}): a schedule's blocks, or
    a service-area file's areas and whether each is added or changed."""

    schedule: SchedulePreview | None = None
    areas: list[AreaImportItem] | None = None


class ChangeBulkIn(InputModel):
    """POST /scheduled-changes/bulk (FR-ADM-01 "select"): delete the checked changes, all of
    which must still be scheduled (else nothing is deleted)."""

    action: Literal["delete"]
    ids: list[str] = Field(min_length=1, max_length=100)

    @field_validator("ids")
    @classmethod
    def _unique(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))


class SuspensionFields(BaseModel):
    """A planned pause of service (FR-ADM-02): where (scope), what (inactive type), when.

    scope_type region: the whole region (target_ids empty); service_area, stop or vehicle:
    the areas, stops or vehicles in target_ids. inactive_type: all_service, or only
    on_demand or reservation calls. The suspension runs from date_from to date_to (both
    included, region calendar), on the weekdays listed (empty = every day), and within
    time_from-time_to on those days (both empty = all day; local wall-clock "HH:MM").
    """

    title: str = Field(min_length=1, max_length=200)
    scope_type: SuspensionScopeType
    target_ids: list[str] = Field(default_factory=list, max_length=200)
    inactive_type: SuspensionInactiveType
    date_from: date
    date_to: date
    time_from: ServiceTime | None = None
    time_to: ServiceTime | None = None
    weekdays: list[Weekday] = Field(default_factory=list, description="Empty = every day")


class ServiceSuspension(SuspensionFields, RegionScoped):
    status: SuspensionStatus = Field(description="Derived from today's date in the region")
    created_by: str | None = None
    created_by_name: str | None = None


class SuspensionIn(SuspensionFields, InputModel):
    """Create or edit a suspension; the provider checks the targets and the order of dates
    and times (SuspensionIn.problems())."""

    @field_validator("target_ids", "weekdays")
    @classmethod
    def _unique(cls, value: list[Any]) -> list[Any]:
        return list(dict.fromkeys(value))

    def problems(self) -> list["FieldError"]:
        """What is wrong with the dates, times, weekdays and targets themselves."""
        errors = []

        def error(field: str, code: str, message: str) -> None:
            errors.append(FieldError(field=field, message=message, code=code))

        if self.date_to < self.date_from:
            error("date_to", "date_order", "Must not be before the first day")
        if (self.time_from is None) != (self.time_to is None):
            missing = "time_to" if self.time_to is None else "time_from"
            error(missing, "time_pair", "Give both times, or neither")
        elif self.time_from is not None and self.time_to is not None:
            if self.time_to <= self.time_from:
                error("time_to", "time_order", "Must be after the start time")
        if self.scope_type == SuspensionScopeType.REGION:
            if self.target_ids:
                error("target_ids", "region_targets", "The whole region has no targets")
        elif not self.target_ids:
            error("target_ids", "missing", "Choose at least one")
        return errors


class SuspensionUpdate(InputModel):
    """PATCH /suspensions/{id}: only the fields sent change (FR-ADM-02 "edit")."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    scope_type: SuspensionScopeType | None = None
    target_ids: list[str] | None = None
    inactive_type: SuspensionInactiveType | None = None
    date_from: date | None = None
    date_to: date | None = None
    time_from: ServiceTime | None = None
    time_to: ServiceTime | None = None
    weekdays: list[Weekday] | None = None
