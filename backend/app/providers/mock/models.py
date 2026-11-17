"""MockProvider tables: the operational data the simulator reads and writes (requirements 4.1).

In M3 this data lives in the dispatch system and ExternalProvider reads it from
there; nothing outside app/providers/mock/ may import these tables (C-5).

Conventions:
- Enum values are stored as plain strings (portable; validated by the schemas).
- Localized names, GeoJSON and small lists are JSON columns.
- Column names match the schema field names, so Schema.model_validate(row) works
  wherever the shapes are the same.
"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, RecordMixin, utcnow


class RegionScopedMixin(RecordMixin):
    region_id: Mapped[str] = mapped_column(ForeignKey("regions.id"), index=True)


class FleetTypedMixin:
    fleet_type: Mapped[str] = mapped_column(String(20), default="drt")


# ---------------------------------------------------------------- reference data


class RegionRow(RecordMixin, Base):
    __tablename__ = "regions"

    code: Mapped[str] = mapped_column(String(8), unique=True)
    name: Mapped[dict[str, str]] = mapped_column(JSON)
    country_code: Mapped[str] = mapped_column(String(2))
    timezone: Mapped[str] = mapped_column(String(64))
    default_locale: Mapped[str] = mapped_column(String(10))
    currency: Mapped[str] = mapped_column(String(3))
    distance_unit: Mapped[str] = mapped_column(String(2))
    phone_country_code: Mapped[str] = mapped_column(String(5))
    minor_age_threshold: Mapped[int]
    map_center: Mapped[dict[str, float]] = mapped_column(JSON)
    map_zoom: Mapped[int]
    is_active: Mapped[bool] = mapped_column(default=True)
    plate_pattern: Mapped[str | None] = mapped_column(String(200))
    first_day_of_week: Mapped[int] = mapped_column(default=0)


class ServiceAreaRow(FleetTypedMixin, RegionScopedMixin, Base):
    __tablename__ = "service_areas"

    name: Mapped[dict[str, str]] = mapped_column(JSON)
    kind: Mapped[str] = mapped_column(String(20))
    description: Mapped[str | None] = mapped_column(String(500))
    geometry: Mapped[dict[str, Any]] = mapped_column(JSON)
    visible_on_map: Mapped[bool] = mapped_column(default=True)


class StopRow(FleetTypedMixin, RegionScopedMixin, Base):
    __tablename__ = "stops"

    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[dict[str, str]] = mapped_column(JSON)
    direction_label: Mapped[dict[str, str] | None] = mapped_column(JSON)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    call_type: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    service_area_id: Mapped[str | None] = mapped_column(ForeignKey("service_areas.id"))
    # Lower-cased names in every language, for portable "search by stop name".
    search_text: Mapped[str] = mapped_column(String(500), default="")

    __table_args__ = (UniqueConstraint("region_id", "code", name="uq_stops_region_code"),)


# ---------------------------------------------------------------- fleet


class OperatorRow(FleetTypedMixin, RegionScopedMixin, Base):
    __tablename__ = "operators"

    name: Mapped[str] = mapped_column(String(100))
    address: Mapped[str] = mapped_column(String(300))
    phone: Mapped[str] = mapped_column(String(32))
    business_reg_no: Mapped[str] = mapped_column(String(40))
    license_file_url: Mapped[str | None] = mapped_column(String(300))
    registered_at: Mapped[datetime] = mapped_column(default=utcnow)
    is_active: Mapped[bool] = mapped_column(default=True)


class VehicleRow(FleetTypedMixin, RegionScopedMixin, Base):
    __tablename__ = "vehicles"

    operator_id: Mapped[str] = mapped_column(ForeignKey("operators.id"), index=True)
    display_name: Mapped[str] = mapped_column(String(20))
    plate_number: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(100))
    model_year: Mapped[int]
    capacity: Mapped[int]
    wheelchair_spaces: Mapped[int] = mapped_column(default=0)
    fuel_type: Mapped[str] = mapped_column(String(20))
    fuel_efficiency: Mapped[float] = mapped_column(Float)
    fuel_efficiency_unit: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="active")
    registered_at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (
        UniqueConstraint("region_id", "plate_number", name="uq_vehicles_region_plate"),
        UniqueConstraint("region_id", "display_name", name="uq_vehicles_region_display_name"),
    )


class DriverRow(FleetTypedMixin, RegionScopedMixin, Base):
    __tablename__ = "drivers"

    operator_id: Mapped[str] = mapped_column(ForeignKey("operators.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(32))
    default_vehicle_id: Mapped[str | None] = mapped_column(ForeignKey("vehicles.id"))
    is_active: Mapped[bool] = mapped_column(default=True)
    registered_at: Mapped[datetime] = mapped_column(default=utcnow)


# ---------------------------------------------------------------- riders


class PassengerRow(RegionScopedMixin, Base):
    __tablename__ = "passengers"

    public_id: Mapped[str] = mapped_column(String(16))
    nickname: Mapped[str] = mapped_column(String(40))
    signup_type: Mapped[str] = mapped_column(String(20))
    is_minor: Mapped[bool] = mapped_column(default=False)
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(32))
    signed_up_at: Mapped[datetime] = mapped_column(default=utcnow)
    status: Mapped[str] = mapped_column(String(20), default="active")

    __table_args__ = (
        UniqueConstraint("region_id", "public_id", name="uq_passengers_region_public_id"),
        # The list's whole default order, newest sign-up first, then public ID: a deep page
        # skips rows inside the index without reading them (D-182, D-185).
        Index("ix_passengers_region_signed_up_public", "region_id", "signed_up_at", "public_id"),
    )


# ---------------------------------------------------------------- calls, trips, events


class CallRow(FleetTypedMixin, RegionScopedMixin, Base):
    __tablename__ = "calls"

    passenger_id: Mapped[str] = mapped_column(ForeignKey("passengers.id"), index=True)
    booking_type: Mapped[str] = mapped_column(String(20))
    channel: Mapped[str] = mapped_column(String(10))
    requested_at: Mapped[datetime]
    reserved_for: Mapped[datetime | None]
    pickup_stop_id: Mapped[str] = mapped_column(ForeignKey("stops.id"))
    dropoff_stop_id: Mapped[str] = mapped_column(ForeignKey("stops.id"))
    party_size: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(20))
    vehicle_id: Mapped[str | None] = mapped_column(ForeignKey("vehicles.id"), index=True)
    est_wait_s: Mapped[int | None]
    picked_up_at: Mapped[datetime | None]
    dropped_off_at: Mapped[datetime | None]
    cancel_reason: Mapped[str | None] = mapped_column(String(300))
    created_by_user_id: Mapped[str | None] = mapped_column(String(36))
    # The pickup window the rider was offered (D-194; migration 0010).
    pickup_window_from: Mapped[datetime | None]
    pickup_window_until: Mapped[datetime | None]

    __table_args__ = (Index("ix_calls_region_requested_at", "region_id", "requested_at"),)


class InquiryRow(RegionScopedMixin, Base):
    """A question a rider sent through the app, and staff's answer (FR-CS-04; migration 0002)."""

    __tablename__ = "inquiries"

    passenger_id: Mapped[str] = mapped_column(ForeignKey("passengers.id"), index=True)
    type: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    answer: Mapped[str | None] = mapped_column(Text)
    answered_by: Mapped[str | None] = mapped_column(String(36))  # console user (no FK, D-022)
    answered_at: Mapped[datetime | None]

    __table_args__ = (Index("ix_inquiries_region_created_at", "region_id", "created_at"),)


class TripRow(FleetTypedMixin, RegionScopedMixin, Base):
    __tablename__ = "trips"

    vehicle_id: Mapped[str] = mapped_column(ForeignKey("vehicles.id"), index=True)
    driver_id: Mapped[str | None] = mapped_column(ForeignKey("drivers.id"))
    operator_id: Mapped[str] = mapped_column(ForeignKey("operators.id"), index=True)
    from_stop_id: Mapped[str] = mapped_column(ForeignKey("stops.id"))
    to_stop_id: Mapped[str] = mapped_column(ForeignKey("stops.id"))
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime]
    distance_m: Mapped[int] = mapped_column(default=0)
    path: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (Index("ix_trips_region_started_at", "region_id", "started_at"),)


class TripCallRow(Base):
    """Which calls a trip carried (Trip.call_ids). A table, so trips can be searched by rider."""

    __tablename__ = "trip_calls"

    trip_id: Mapped[str] = mapped_column(
        ForeignKey("trips.id", ondelete="CASCADE"), primary_key=True
    )
    call_id: Mapped[str] = mapped_column(
        ForeignKey("calls.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class EventRow(RegionScopedMixin, Base):
    __tablename__ = "events"

    ts: Mapped[datetime]
    type: Mapped[str] = mapped_column(String(30))
    vehicle_id: Mapped[str | None] = mapped_column(ForeignKey("vehicles.id"))
    stop_id: Mapped[str | None] = mapped_column(ForeignKey("stops.id"))
    call_id: Mapped[str | None] = mapped_column(ForeignKey("calls.id"))
    passenger_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    __table_args__ = (Index("ix_events_region_ts", "region_id", "ts"),)


class VehicleLiveStateRow(Base):
    """Latest known position and status of each vehicle (one row per vehicle)."""

    __tablename__ = "vehicle_live_states"

    vehicle_id: Mapped[str] = mapped_column(
        ForeignKey("vehicles.id", ondelete="CASCADE"), primary_key=True
    )
    region_id: Mapped[str] = mapped_column(ForeignKey("regions.id"), index=True)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    heading_deg: Mapped[float] = mapped_column(Float, default=0.0)
    speed_mps: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(20), default="offline")
    onboard_count: Mapped[int] = mapped_column(default=0)
    assigned_waiting_count: Mapped[int] = mapped_column(default=0)
    next_stop_id: Mapped[str | None] = mapped_column(ForeignKey("stops.id"))
    driver_id: Mapped[str | None] = mapped_column(ForeignKey("drivers.id"))
    planned_stop_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


# ---------------------------------------------------------------- planning and rules


class ScheduleRow(FleetTypedMixin, RegionScopedMixin, Base):
    __tablename__ = "schedules"

    operator_id: Mapped[str] = mapped_column(ForeignKey("operators.id"), index=True)
    effective_from: Mapped[date]
    timezone: Mapped[str] = mapped_column(String(64))
    source_file_name: Mapped[str | None] = mapped_column(String(200))
    registered_at: Mapped[datetime] = mapped_column(default=utcnow)
    status: Mapped[str] = mapped_column(String(20))


class ScheduleBlockRow(RegionScopedMixin, Base):
    """Local wall-clock times "HH:MM" (00:00-29:59) in the schedule's timezone."""

    __tablename__ = "schedule_blocks"

    schedule_id: Mapped[str] = mapped_column(
        ForeignKey("schedules.id", ondelete="CASCADE"), index=True
    )
    vehicle_id: Mapped[str] = mapped_column(ForeignKey("vehicles.id"))
    weekday: Mapped[int]
    start_time: Mapped[str] = mapped_column(String(5))
    end_time: Mapped[str] = mapped_column(String(5))
    kind: Mapped[str] = mapped_column(String(20))


class OperatingRulesRow(FleetTypedMixin, RegionScopedMixin, Base):
    __tablename__ = "operating_rules"

    operator_id: Mapped[str] = mapped_column(ForeignKey("operators.id"), unique=True)
    max_wait_s: Mapped[int]
    max_detour_pct: Mapped[int]
    arrival_notice_s: Mapped[int]
    arrival_notice_m: Mapped[int]
    updated_by: Mapped[str | None] = mapped_column(String(36))


class SuspensionRow(RegionScopedMixin, Base):
    """A planned pause of service (FR-ADM-02; migration 0007). Dates are the region's local
    service days, times local "HH:MM" (00:00-29:59); empty weekdays = every day."""

    __tablename__ = "service_suspensions"

    title: Mapped[str] = mapped_column(String(200))
    scope_type: Mapped[str] = mapped_column(String(20))
    target_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    inactive_type: Mapped[str] = mapped_column(String(20))
    date_from: Mapped[date]
    date_to: Mapped[date] = mapped_column(index=True)
    time_from: Mapped[str | None] = mapped_column(String(5))
    time_to: Mapped[str | None] = mapped_column(String(5))
    weekdays: Mapped[list[int]] = mapped_column(JSON, default=list)
    created_by: Mapped[str | None] = mapped_column(String(36))  # console user (no FK, D-022)
