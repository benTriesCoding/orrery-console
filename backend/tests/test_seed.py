"""The demo seed loads the counts from requirements 9.1 per region and is idempotent."""

import json
import shutil
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import Base, get_sessionmaker
from app.providers.mock.models import (
    DriverRow,
    OperatingRulesRow,
    OperatorRow,
    PassengerRow,
    RegionRow,
    ScheduleBlockRow,
    ServiceAreaRow,
    StopRow,
    VehicleRow,
)
from app.providers.mock.seed import (
    PASSENGERS_PER_REGION,
    PassengerSettings,
    SeedError,
    region_folders,
    seed_region,
)

# Rows per region, by region code. Every seed folder must have an entry here.
EXPECTED: dict[str, dict[type[Base], int]] = {
    "DJ": {
        ServiceAreaRow: 2,
        StopRow: 40,
        OperatorRow: 1,
        VehicleRow: 7,
        DriverRow: 7,
        OperatingRulesRow: 1,
        PassengerRow: 300,
        ScheduleBlockRow: 276,
    },
    "LV": {  # Lumen Valley Demo (12.1b): the same shape, from seed files only (FR-SIM-10)
        ServiceAreaRow: 2,
        StopRow: 40,
        OperatorRow: 1,
        VehicleRow: 7,
        DriverRow: 7,
        OperatingRulesRow: 1,
        PassengerRow: 300,
        ScheduleBlockRow: 276,
    },
}
DEMO_FOLDER = get_settings().seed_dir / "daejeon-demo"


async def _region_id(code: str) -> str:
    async with get_sessionmaker()() as session:
        region_id = await session.scalar(select(RegionRow.id).where(RegionRow.code == code))
    assert region_id is not None, code
    return region_id


async def _count(model: type[Base], region_id: str) -> int:
    column = model.__table__.c.region_id  # every counted table belongs to a region
    statement = select(func.count()).select_from(model).where(column == region_id)
    async with get_sessionmaker()() as session:
        return int(await session.scalar(statement) or 0)


async def _check_counts() -> None:
    async with get_sessionmaker()() as session:
        codes = set((await session.scalars(select(RegionRow.code))).all())
    assert codes == set(EXPECTED)
    for code, counts in EXPECTED.items():
        region_id = await _region_id(code)
        for model, expected in counts.items():
            assert await _count(model, region_id) == expected, (code, model.__tablename__)


async def test_every_seed_folder_is_expected(seeded_database: str) -> None:
    assert len(region_folders(get_settings().seed_dir)) == len(EXPECTED)


async def test_seed_counts(seeded_database: str) -> None:
    await _check_counts()


async def test_seed_demo_details(seeded_database: str) -> None:
    region_id = await _region_id("DJ")
    async with get_sessionmaker()() as session:
        region = await session.get_one(RegionRow, region_id)
        minors = await session.scalar(
            select(func.count())
            .select_from(PassengerRow)
            .where(PassengerRow.region_id == region_id, PassengerRow.is_minor)
        )
        capacities = sorted(
            (
                await session.scalars(
                    select(VehicleRow.capacity).where(VehicleRow.region_id == region_id)
                )
            ).all()
        )
        stop_codes = select(StopRow.code).where(StopRow.region_id == region_id)
        codes = set((await session.scalars(stop_codes)).all())
        rules = (
            await session.scalars(
                select(OperatingRulesRow).where(OperatingRulesRow.region_id == region_id)
            )
        ).one()
        phones = (
            await session.scalars(
                select(PassengerRow.phone).where(
                    PassengerRow.region_id == region_id, PassengerRow.phone.is_not(None)
                )
            )
        ).all()

    assert (region.code, region.timezone, region.currency, region.distance_unit) == (
        "DJ",
        "Asia/Seoul",
        "KRW",
        "km",
    )
    assert minors == 15  # 5 % of 300, flag only
    assert capacities == [9, 15, 15, 15, 15, 15, 15]  # DJ01-05 + DJ-T: 15 seats, DJ06: 9
    assert codes == {f"DJ{n}" for n in range(1, 41)}
    assert (rules.max_wait_s, rules.max_detour_pct) == (3600, 50)
    assert (rules.arrival_notice_s, rules.arrival_notice_m) == (180, 500)
    # Placeholder phones from passengers.json: 010-0000-1001 for passenger 1, and so on.
    assert phones and all(phone.startswith("010-0000-1") for phone in phones)


async def test_second_region_details(seeded_database: str) -> None:
    region_id = await _region_id("LV")
    async with get_sessionmaker()() as session:
        region = await session.get_one(RegionRow, region_id)
        vehicles = (
            await session.scalars(select(VehicleRow).where(VehicleRow.region_id == region_id))
        ).all()
        riders = (
            await session.scalars(select(PassengerRow).where(PassengerRow.region_id == region_id))
        ).all()
        stop_codes = select(StopRow.code).where(StopRow.region_id == region_id)
        codes = set((await session.scalars(stop_codes)).all())

    settings = (
        region.country_code,
        region.timezone,
        region.currency,
        region.distance_unit,
        region.default_locale,
        region.phone_country_code,
        region.minor_age_threshold,
        region.first_day_of_week,
    )
    assert settings == ("US", "America/Los_Angeles", "USD", "mi", "en", "+1", 18, 6)
    assert codes == {f"LV{n}" for n in range(1, 41)}
    assert sorted(vehicle.display_name for vehicle in vehicles) == [
        "LV-T",
        "LV01",
        "LV02",
        "LV03",
        "LV04",
        "LV05",
        "LV06",
    ]
    assert {vehicle.fuel_efficiency_unit for vehicle in vehicles} == {"mpg"}
    assert sum(rider.is_minor for rider in riders) == 15
    assert all(rider.public_id.startswith("LV") for rider in riders)
    # No Korean names or numbers: English and Spanish names, 555-01xx numbers.
    assert all(not any("가" <= char <= "힣" for char in r.nickname) for r in riders)
    phones = [rider.phone for rider in riders if rider.phone is not None]
    assert phones and all(" 555-01" in phone for phone in phones)


async def test_seed_is_idempotent(seeded_database: str) -> None:
    for folder in region_folders(get_settings().seed_dir):
        async with get_sessionmaker()() as session:
            report = await seed_region(session, folder, get_settings().sim_seed)
            await session.commit()
        assert report.created == {}
    await _check_counts()


# ---------------------------------------------------------------- passengers.json


def _settings(**changes: object) -> dict[str, object]:
    data: dict[str, object] = {
        "names": [{"faker_locale": "en_US", "share": 100, "style": "user_name"}],
        "phones": [{"prefix": "(916) 555-01", "first": 0, "digits": 2}] * 3,
    }
    return {**data, **changes}


def test_phone_numbers_continue_from_block_to_block() -> None:
    settings = PassengerSettings.model_validate(
        _settings(
            phones=[
                {"prefix": "(916) 555-01", "first": 0, "digits": 2},
                {"prefix": "(279) 555-01", "first": 0, "digits": 2},
                {"prefix": "(530) 555-01", "first": 0, "digits": 2},
            ]
        )
    )
    assert [settings.phone(n) for n in (1, 2, 100, 101, 300)] == [
        "(916) 555-0100",
        "(916) 555-0101",
        "(916) 555-0199",
        "(279) 555-0100",
        "(530) 555-0199",
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"names": []},
        {"names": [{"faker_locale": "en_US", "share": 0, "style": "user_name"}]},
        {"names": [{"faker_locale": "english", "share": 100, "style": "user_name"}]},
        {"names": [{"faker_locale": "en_US", "share": 100, "style": "full_name"}]},
        {
            "names": [
                {"faker_locale": "en_US", "share": 50, "style": "user_name"},
                {"faker_locale": "en_US", "share": 50, "style": "given_name_number"},
            ]
        },
        {"phones": [{"prefix": "(916) 555-01", "first": 0, "digits": 2}]},  # 100 < 300
        {"phones": [{"prefix": "010-0000-", "first": 10000, "digits": 4}]},
        {"extra": True},
    ],
    ids=[
        "no-names",
        "zero-share",
        "bad-locale",
        "bad-style",
        "locale-twice",
        "too-few-numbers",
        "first-too-long",
        "unknown-key",
    ],
)
def test_bad_passenger_settings_are_refused(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        PassengerSettings.model_validate(_settings(**changes))


def _copy_demo(tmp_path: Path) -> Path:
    folder = tmp_path / "copy-demo"
    shutil.copytree(DEMO_FOLDER, folder)
    return folder


async def test_missing_passengers_file_stops_the_seed(database_url: str, tmp_path: Path) -> None:
    folder = _copy_demo(tmp_path)
    (folder / "passengers.json").unlink()
    async with get_sessionmaker()() as session:
        with pytest.raises(SeedError, match=r"passengers\.json"):
            await seed_region(session, folder, 7)


async def test_unknown_faker_locale_stops_the_seed(database_url: str, tmp_path: Path) -> None:
    folder = _copy_demo(tmp_path)
    (folder / "passengers.json").write_text(
        json.dumps(_settings(names=[{"faker_locale": "xx_YY", "share": 1, "style": "user_name"}])),
        encoding="utf-8",
    )
    async with get_sessionmaker()() as session:
        with pytest.raises(SeedError, match="xx_YY"):
            await seed_region(session, folder, 7)
        assert await session.scalar(select(func.count()).select_from(RegionRow)) == 0


async def test_passengers_follow_the_regions_file(database_url: str, tmp_path: Path) -> None:
    folder = _copy_demo(tmp_path)
    (folder / "passengers.json").write_text(json.dumps(_settings()), encoding="utf-8")
    async with get_sessionmaker()() as session:
        await seed_region(session, folder, 7)
        await session.commit()
        riders = (await session.scalars(select(PassengerRow))).all()

    assert len(riders) == PASSENGERS_PER_REGION
    # English user names only: no Hangul, no "<given name><two digits>" pattern needed.
    assert all(rider.nickname.isascii() for rider in riders)
    phones = {rider.phone for rider in riders if rider.phone is not None}
    assert phones and all(phone.startswith("(916) 555-01") for phone in phones)
