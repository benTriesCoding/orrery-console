"""Load demo regions from seed/<region>/ into the MockProvider tables (requirements 9.1).

Idempotent: every record is looked up by a natural key (region code, stop code,
plate, public ID, or "seed:<key>" in external_ref) and only created when missing.
Existing rows are never changed, so running it again - for example on every
Docker start - keeps edits made through the console.

Generated data is deterministic for a given seed (SIM_SEED):
- 300 passengers per region, made as the region's passengers.json says (FR-SIM-10):
  nicknames from one or more Faker locales with their shares, and placeholder phone
  numbers from blocks of numbers. About 5% minors (a flag only, never a birth date),
  mixed sign-up types, emails at the reserved example.com/.net/.org domains.
- One weekly schedule per operator: 06:00-22:00 blocks per vehicle with
  staggered breaks, in local wall-clock time (NFR-I18N-09).
"""

import json
import random
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from faker import Faker
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import Base, new_id
from app.providers.mock.models import (
    DriverRow,
    OperatingRulesRow,
    OperatorRow,
    PassengerRow,
    RegionRow,
    ScheduleBlockRow,
    ScheduleRow,
    ServiceAreaRow,
    StopRow,
    VehicleRow,
)
from app.schemas.common import AreaGeometry, UtcDatetime
from app.schemas.fleet import DriverIn, OperatorIn, VehicleIn
from app.schemas.network import StopIn
from app.schemas.region import Region
from simulator.personas import DemandDataError, DemandProfile, load_demand_profile
from simulator.roads import RoadDataError, RoadNetwork, load_roads

PASSENGERS_PER_REGION = 300
MINOR_SHARE = 0.05
SCHEDULE_EFFECTIVE_FROM = date(2026, 9, 1)
MAILBOX_LOCALE = "en_US"  # email mailboxes are always plain ASCII user names

_datetime = TypeAdapter(UtcDatetime)
_geometry: TypeAdapter[Any] = TypeAdapter(AreaGeometry)


class SeedError(Exception):
    """A seed file is missing or invalid. The message names the file and item."""


class NameSource(BaseModel):
    """Where a share of the generated nicknames comes from (passengers.json `names`).

    style "given_name_number": a given name and two digits, e.g. "Minji42";
    style "user_name": a user name, e.g. "troygrant".
    """

    model_config = ConfigDict(extra="forbid")

    faker_locale: str = Field(pattern=r"^[a-z]{2}_[A-Z]{2}$")
    share: int = Field(gt=0, le=100)
    style: Literal["given_name_number", "user_name"]


class PhoneBlock(BaseModel):
    """A block of placeholder numbers: prefix + first, first + 1, ... (zero-padded)."""

    model_config = ConfigDict(extra="forbid")

    prefix: str = Field(min_length=1, max_length=24)
    first: int = Field(ge=0)
    digits: int = Field(ge=1, le=8)

    @model_validator(mode="after")
    def _first_fits(self) -> "PhoneBlock":
        if self.first >= 10**self.digits:
            raise ValueError(f"first must have at most {self.digits} digits")
        return self

    @property
    def size(self) -> int:
        return int(10**self.digits) - self.first

    def number(self, index: int) -> str:
        return f"{self.prefix}{self.first + index:0{self.digits}d}"


class PassengerSettings(BaseModel):
    """passengers.json: how a region's generated passengers look (FR-SIM-10)."""

    model_config = ConfigDict(extra="forbid")

    names: list[NameSource] = Field(min_length=1)
    phones: list[PhoneBlock] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> "PassengerSettings":
        locales = [source.faker_locale for source in self.names]
        if len(set(locales)) != len(locales):
            raise ValueError("each faker_locale may appear only once in names")
        if sum(block.size for block in self.phones) < PASSENGERS_PER_REGION:
            raise ValueError(f"phones must hold at least {PASSENGERS_PER_REGION} numbers")
        return self

    def phone(self, number: int) -> str:
        """The placeholder phone of passenger `number` (1-based), taken block by block."""
        index = number - 1
        for block in self.phones:
            if index < block.size:
                return block.number(index)
            index -= block.size
        raise IndexError(number)  # cannot happen: _check makes the blocks large enough


@dataclass
class SeedReport:
    region_code: str
    created: dict[str, int] = field(default_factory=dict)
    existing: dict[str, int] = field(default_factory=dict)

    def count(self, entity: str, *, created: bool) -> None:
        bucket = self.created if created else self.existing
        bucket[entity] = bucket.get(entity, 0) + 1


# ---------------------------------------------------------------- file helpers


def _read_json(folder: Path, name: str) -> Any:
    path = folder / name
    if not path.is_file():
        raise SeedError(f"missing seed file: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise SeedError(f"{path}: invalid JSON ({exc})") from exc


def _validated[T](model: type[T], data: dict[str, Any], where: str) -> T:
    try:
        return TypeAdapter(model).validate_python(data)
    except ValidationError as exc:
        raise SeedError(f"{where}: {exc}") from exc


async def _get_or_create[RowT: Base](
    session: AsyncSession,
    report: SeedReport,
    model: type[RowT],
    lookup: dict[str, Any],
    values: dict[str, Any],
) -> RowT:
    """Return the row matching `lookup`, creating it from `values` if missing."""
    existing = await session.scalar(select(model).filter_by(**lookup))
    if existing is not None:
        report.count(model.__tablename__, created=False)
        return existing
    row = model(id=new_id(), **lookup, **values)
    session.add(row)
    await session.flush()  # write now, so rows that reference this one can follow
    report.count(model.__tablename__, created=True)
    return row


# ---------------------------------------------------------------- loader


async def seed_region(session: AsyncSession, folder: Path, seed: int) -> SeedReport:
    """Seed one region folder. The caller commits."""
    region_data = _read_json(folder, "region.json")
    region_in = _validated(
        Region,
        {
            **region_data,
            "id": "-",
            "created_at": datetime.now(UTC),
            "updated_at": datetime.now(UTC),
        },
        f"{folder.name}/region.json",
    )
    passenger_settings = _passenger_settings(folder)
    region_roads(folder)  # a broken roads.json stops the seed, like any other seed file
    region_demand(folder)  # so does a broken demand.json
    report = SeedReport(region_code=region_in.code)
    region = await _get_or_create(
        session,
        report,
        RegionRow,
        {"code": region_in.code},
        region_in.model_dump(
            mode="json", exclude={"id", "code", "created_at", "updated_at", "external_ref"}
        ),
    )
    scoped = {"region_id": region.id}

    # Service areas, by "seed:<key>"
    area_ids: dict[str, str] = {}
    for index, feature in enumerate(_read_json(folder, "service_areas.geojson")["features"]):
        where = f"{folder.name}/service_areas.geojson feature {index}"
        props = dict(feature["properties"])
        key = props.pop("key")
        try:
            geometry = _geometry.dump_python(_geometry.validate_python(feature["geometry"]))
        except ValidationError as exc:
            raise SeedError(f"{where}: {exc}") from exc
        area = await _get_or_create(
            session,
            report,
            ServiceAreaRow,
            {**scoped, "external_ref": f"seed:{key}"},
            {**props, "geometry": geometry},
        )
        area_ids[key] = area.id

    # Stops, by code
    for index, feature in enumerate(_read_json(folder, "stops.geojson")["features"]):
        where = f"{folder.name}/stops.geojson feature {index}"
        props = dict(feature["properties"])
        area_key = props.pop("service_area", None)
        if area_key is not None and area_key not in area_ids:
            raise SeedError(f"{where}: unknown service_area {area_key!r}")
        lng, lat = feature["geometry"]["coordinates"]
        stop = _validated(StopIn, {**props, "lat": lat, "lng": lng}, where)
        names = list(stop.name.values()) + list((stop.direction_label or {}).values())
        await _get_or_create(
            session,
            report,
            StopRow,
            {**scoped, "code": stop.code},
            {
                **stop.model_dump(mode="json", exclude={"code"}),
                "service_area_id": area_ids.get(area_key) if area_key else None,
                "search_text": " ".join(names).lower(),
            },
        )

    # Operators, by "seed:<key>"
    operator_ids: dict[str, str] = {}
    for index, item in enumerate(_read_json(folder, "operators.json")):
        where = f"{folder.name}/operators.json item {index}"
        data = dict(item)
        key = data.pop("key")
        registered_at = _datetime.validate_python(data.pop("registered_at"))
        operator_in = _validated(OperatorIn, data, where)
        operator = await _get_or_create(
            session,
            report,
            OperatorRow,
            {**scoped, "external_ref": f"seed:{key}"},
            {**operator_in.model_dump(mode="json"), "registered_at": registered_at},
        )
        operator_ids[key] = operator.id

    def operator_id(key: str, where: str) -> str:
        if key not in operator_ids:
            raise SeedError(f"{where}: unknown operator {key!r}")
        return operator_ids[key]

    # Vehicles, by display name
    vehicle_ids: dict[str, str] = {}
    scheduled_vehicles: list[tuple[str, str]] = []  # (operator_id, vehicle_id)
    for index, item in enumerate(_read_json(folder, "vehicles.json")):
        where = f"{folder.name}/vehicles.json item {index}"
        data = dict(item)
        owner = operator_id(data.pop("operator"), where)
        status = data.pop("status", "active")
        is_test = bool(data.pop("test_vehicle", False))
        registered_at = _datetime.validate_python(data.pop("registered_at"))
        vehicle_in = _validated(VehicleIn, {**data, "operator_id": owner}, where)
        if region_in.plate_pattern and not _matches(
            region_in.plate_pattern, vehicle_in.plate_number
        ):
            raise SeedError(f"{where}: plate does not match the region's plate_pattern")
        vehicle = await _get_or_create(
            session,
            report,
            VehicleRow,
            {**scoped, "display_name": vehicle_in.display_name},
            {
                **vehicle_in.model_dump(mode="json", exclude={"display_name"}),
                "status": status,
                "registered_at": registered_at,
            },
        )
        vehicle_ids[vehicle_in.display_name] = vehicle.id
        if not is_test:
            scheduled_vehicles.append((owner, vehicle.id))

    # Drivers, by "seed:<key>"
    for index, item in enumerate(_read_json(folder, "drivers.json")):
        where = f"{folder.name}/drivers.json item {index}"
        data = dict(item)
        key = data.pop("key")
        owner = operator_id(data.pop("operator"), where)
        default_vehicle = data.pop("default_vehicle", None)
        if default_vehicle is not None and default_vehicle not in vehicle_ids:
            raise SeedError(f"{where}: unknown default_vehicle {default_vehicle!r}")
        registered_at = _datetime.validate_python(data.pop("registered_at"))
        driver_in = _validated(
            DriverIn,
            {
                **data,
                "operator_id": owner,
                "default_vehicle_id": vehicle_ids.get(default_vehicle) if default_vehicle else None,
            },
            where,
        )
        await _get_or_create(
            session,
            report,
            DriverRow,
            {**scoped, "external_ref": f"seed:{key}"},
            {**driver_in.model_dump(mode="json"), "registered_at": registered_at},
        )

    # Operating rules, one row per operator
    for index, item in enumerate(_read_json(folder, "operating_rules.json")):
        where = f"{folder.name}/operating_rules.json item {index}"
        data = dict(item)
        owner = operator_id(data.pop("operator"), where)
        await _get_or_create(
            session, report, OperatingRulesRow, {**scoped, "operator_id": owner}, data
        )

    # Generated: passengers and weekly schedules
    await _seed_passengers(session, report, region.id, region_in.code, passenger_settings, seed)
    for owner in sorted(set(operator_ids.values())):
        vehicles = [vehicle for op, vehicle in scheduled_vehicles if op == owner]
        await _seed_schedule(session, report, region.id, region_in.timezone, owner, vehicles)
    return report


def _matches(pattern: str, value: str) -> bool:
    return re.fullmatch(pattern, value) is not None


# ---------------------------------------------------------------- generated passengers


def _passenger_settings(folder: Path) -> PassengerSettings:
    where = f"{folder.name}/passengers.json"
    settings = _validated(PassengerSettings, _read_json(folder, "passengers.json"), where)
    for source in settings.names:
        try:
            Faker(source.faker_locale)
        except AttributeError as exc:
            raise SeedError(f"{where}: Faker has no locale {source.faker_locale!r}") from exc
    return settings


def _fakers(settings: PassengerSettings, seed: int) -> dict[str, Faker]:
    """One Faker per locale, seeded seed, seed + 1, ... in the order of `names`; the
    mailbox locale is added after them when no share uses it."""
    locales = [source.faker_locale for source in settings.names]
    if MAILBOX_LOCALE not in locales:
        locales.append(MAILBOX_LOCALE)
    fakers: dict[str, Faker] = {}
    for offset, locale in enumerate(locales):
        fakers[locale] = Faker(locale)
        fakers[locale].seed_instance(seed + offset)
    return fakers


def _name_source(settings: PassengerSettings, draw: float) -> NameSource:
    """The source whose share contains `draw` (0 <= draw < 1)."""
    total = sum(source.share for source in settings.names)
    upper = 0
    for source in settings.names:
        upper += source.share
        if draw < upper / total:
            return source
    return settings.names[-1]


def _nickname(source: NameSource, faker: Faker, rng: random.Random) -> str:
    if source.style == "given_name_number":
        return f"{faker.first_name()}{rng.randint(10, 99)}"
    return str(faker.user_name())[:40]


async def _seed_passengers(
    session: AsyncSession,
    report: SeedReport,
    region_id: str,
    region_code: str,
    settings: PassengerSettings,
    seed: int,
) -> None:
    rng = random.Random(seed)
    fakers = _fakers(settings, seed)
    minors = set(
        rng.sample(range(PASSENGERS_PER_REGION), round(PASSENGERS_PER_REGION * MINOR_SHARE))
    )
    first_signup = datetime(2025, 6, 1, tzinfo=UTC)
    signup_span_s = int((datetime(2026, 10, 1, tzinfo=UTC) - first_signup).total_seconds())
    domains = ("example.com", "example.net", "example.org")

    for number in range(1, PASSENGERS_PER_REGION + 1):
        source = _name_source(settings, rng.random())
        nickname = _nickname(source, fakers[source.faker_locale], rng)
        signup_type = rng.choices(
            ("app_phone", "app_email", "app_social", "staff_registered"), weights=(45, 25, 20, 10)
        )[0]
        has_phone = signup_type in ("app_phone", "staff_registered") or rng.random() < 0.3
        has_email = signup_type in ("app_email", "app_social")
        mailbox = fakers[MAILBOX_LOCALE].user_name()
        status = rng.choices(("active", "withdrawn", "suspended"), weights=(96, 3, 1))[0]
        await _get_or_create(
            session,
            report,
            PassengerRow,
            {"region_id": region_id, "public_id": f"{region_code}{number:06d}"},
            {
                "nickname": nickname,
                "signup_type": signup_type,
                "is_minor": (number - 1) in minors,
                "phone": settings.phone(number) if has_phone else None,
                "email": f"{mailbox}{number}@{rng.choice(domains)}" if has_email else None,
                "signed_up_at": first_signup + timedelta(seconds=rng.randrange(signup_span_s)),
                "status": status,
            },
        )


# ---------------------------------------------------------------- generated schedules


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def vehicle_day_blocks(index: int, weekday: int) -> list[tuple[str, str, str]]:
    """Blocks (start, end, kind) for the index-th vehicle on a weekday (0 = Monday).

    06:00-22:00 with a 60-minute lunch break and a 30-minute evening break,
    staggered by vehicle so the fleet never pauses all at once. From the fifth
    vehicle on, vehicles rest at weekends; the sixth runs a reserved-service block.
    """
    if weekday >= 5 and index >= 4:
        return []
    lunch = 11 * 60 + 30 * index
    evening = 17 * 60 + 20 * index
    afternoon: list[tuple[str, str, str]] = [(_hhmm(lunch + 60), _hhmm(evening), "in_service")]
    if index == 5:
        afternoon = [
            (_hhmm(lunch + 60), "15:00", "in_service"),
            ("15:00", "16:30", "reserved_service"),
            ("16:30", _hhmm(evening), "in_service"),
        ]
    return [
        ("06:00", "06:30", "prep_wrapup"),
        ("06:30", _hhmm(lunch), "in_service"),
        (_hhmm(lunch), _hhmm(lunch + 60), "break"),
        *afternoon,
        (_hhmm(evening), _hhmm(evening + 30), "break"),
        (_hhmm(evening + 30), "21:30", "in_service"),
        ("21:30", "22:00", "prep_wrapup"),
    ]


async def _seed_schedule(
    session: AsyncSession,
    report: SeedReport,
    region_id: str,
    timezone: str,
    operator_id: str,
    vehicle_ids: list[str],
) -> None:
    lookup = {"region_id": region_id, "external_ref": f"seed:schedule:{operator_id}"}
    if await session.scalar(select(ScheduleRow).filter_by(**lookup)) is not None:
        report.count(ScheduleRow.__tablename__, created=False)
        return
    schedule = await _get_or_create(
        session,
        report,
        ScheduleRow,
        lookup,
        {
            "operator_id": operator_id,
            "effective_from": SCHEDULE_EFFECTIVE_FROM,
            "timezone": timezone,
            "source_file_name": "demo-schedule-2026-09.xlsx",
            "registered_at": datetime(2026, 8, 25, tzinfo=UTC),
            "status": "active",
        },
    )
    for index, vehicle_id in enumerate(vehicle_ids):
        for weekday in range(7):
            for start, end, kind in vehicle_day_blocks(index, weekday):
                session.add(
                    ScheduleBlockRow(
                        id=new_id(),
                        region_id=region_id,
                        schedule_id=schedule.id,
                        vehicle_id=vehicle_id,
                        weekday=weekday,
                        start_time=start,
                        end_time=end,
                        kind=kind,
                    )
                )
                report.count(ScheduleBlockRow.__tablename__, created=True)


# ---------------------------------------------------------------- all regions


def region_roads(folder: Path) -> RoadNetwork | None:
    """The region folder's roads (roads.json and road_speeds.json, D-190), or None."""
    try:
        return load_roads(folder)
    except RoadDataError as error:
        raise SeedError(str(error)) from error


def region_demand(folder: Path) -> DemandProfile | None:
    """The region folder's demand.json (personas, D-195), checked against its stops."""
    stops = _read_json(folder, "stops.geojson").get("features", [])
    codes = [feature.get("properties", {}).get("code", "") for feature in stops]
    try:
        return load_demand_profile(folder, codes)
    except DemandDataError as error:
        raise SeedError(str(error)) from error


def demand_for_region(seed_dir: Path, region_code: str) -> DemandProfile | None:
    """The demand profile of the seed folder whose region.json has this code, or None."""
    if not seed_dir.is_dir():
        return None
    for folder in region_folders(seed_dir):
        if _read_json(folder, "region.json").get("code") == region_code:
            return region_demand(folder)
    return None


def roads_for_region(seed_dir: Path, region_code: str) -> RoadNetwork | None:
    """The roads of the seed folder whose region.json has this code, or None (no such
    folder, e.g. a region made in tests, or no roads.json)."""
    if not seed_dir.is_dir():
        return None
    for folder in region_folders(seed_dir):
        if _read_json(folder, "region.json").get("code") == region_code:
            return region_roads(folder)
    return None


def region_folders(seed_dir: Path) -> list[Path]:
    """Every sub-folder of seed_dir that contains a region.json (FR-SIM-10)."""
    if not seed_dir.is_dir():
        raise SeedError(f"seed folder not found: {seed_dir}")
    return sorted(path for path in seed_dir.iterdir() if (path / "region.json").is_file())
