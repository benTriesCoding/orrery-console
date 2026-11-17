"""Setup for the provider contract tests (requirements 6.1 P-5, 13.1).

Every provider must pass tests/contract/. Each provider brings a ContractWorld: the
provider object plus the few facts the tests need about its data (a region, an
operator with vehicles, a vehicle of another operator, a time window with calls and
trips, a new vehicle, operator and driver the region would accept) and a way to let time
pass. The tests
only use the provider contract (app/providers/base.py), never a provider's internals.

Today only "mock" is set up. ExternalProvider (Milestone 3) adds its own setup to SETUPS,
for example against the dispatch system's test environment, and must pass the same tests
unchanged.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.providers.base import DispatchProvider
from app.providers.mock.models import OperatorRow, VehicleRow
from app.providers.mock.provider import MockProvider
from app.providers.mock.refs import operator_id_by_seed_key, region_id_by_code
from app.providers.mock.runtime import SimulationRuntime
from app.schemas.enums import FuelEfficiencyUnit, FuelType
from app.schemas.fleet import DriverIn, OperatorIn, VehicleIn
from app.schemas.query import RegionScope


@dataclass
class ContractWorld:
    provider: DispatchProvider
    region_id: str
    operator_id: str  # an operator with vehicles in the region
    foreign_vehicle_id: str  # a vehicle of another operator in the same region
    period: tuple[datetime, datetime]  # a time window that has calls and trips
    advance: Callable[[int], Awaitable[None]]  # let that many minutes pass
    new_vehicle: VehicleIn  # valid for the region, for `operator_id`, not stored yet
    new_operator: OperatorIn  # valid for the region, not stored yet
    new_driver: DriverIn  # valid for the region, for `operator_id`, no default vehicle
    invalid_plate: str | None  # a plate the region's plate format rejects (None: free text)

    def scope(self, *, operator: bool = False, region_id: str | None = None) -> RegionScope:
        return RegionScope(
            region_ids=frozenset({region_id or self.region_id}),
            operator_id=self.operator_id if operator else None,
        )


# ---------------------------------------------------------------- mock

MONDAY_9AM = datetime(2026, 10, 5, 9, 0, tzinfo=ZoneInfo("Asia/Seoul")).astimezone(UTC)
HISTORY = timedelta(hours=2)


@asynccontextmanager
async def _mock_world() -> AsyncIterator[ContractWorld]:
    """The demo seed, DJ06 moved to a second operator, two simulated hours from Monday 9:00."""
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        region_id = await region_id_by_code(session, "DJ")
        assert region_id is not None
        own = await operator_id_by_seed_key(session, region_id, "hanbit-transit")
        assert own is not None
        other = OperatorRow(
            region_id=region_id,
            name="Test Operator Two",
            address="2 Test-ro (fictional)",
            phone="042-000-0002",
            business_reg_no="000-00-00002",
        )
        session.add(other)
        await session.flush()
        await session.execute(
            update(VehicleRow).where(VehicleRow.display_name == "DJ06").values(operator_id=other.id)
        )
        foreign = await session.scalar(
            select(VehicleRow.id).where(VehicleRow.display_name == "DJ06")
        )
        assert foreign is not None
        await session.commit()

    wall = [0.0]
    runtime = SimulationRuntime(
        sessionmaker, seed=42, speed=60, start=MONDAY_9AM, wall=lambda: wall[0]
    )
    await runtime.load()
    provider = MockProvider(settings=get_settings())  # SIM_ENABLED=false: no own runtime
    provider.use_runtime(runtime)

    async def advance(minutes: int) -> None:
        for _ in range(minutes // 10):  # one tick per 10 simulated minutes
            wall[0] += 10  # 10 wall seconds x 60
            await runtime.tick()

    await runtime.tick()
    await advance(int(HISTORY.total_seconds() // 60))
    yield ContractWorld(
        provider=provider,
        region_id=region_id,
        operator_id=own,
        foreign_vehicle_id=foreign,
        period=(MONDAY_9AM, MONDAY_9AM + HISTORY),
        advance=advance,
        new_vehicle=VehicleIn(
            operator_id=own,
            display_name="DJ90",
            plate_number="00바2090",
            model="Test Shuttle (fictional)",
            model_year=2025,
            capacity=12,
            wheelchair_spaces=1,
            fuel_type=FuelType.ELECTRIC,
            fuel_efficiency=1.4,
            fuel_efficiency_unit=FuelEfficiencyUnit.KM_PER_KWH,
        ),
        invalid_plate="AB-1234",
        new_operator=OperatorIn(
            name="Test Operator Three",
            address="3 Test-ro (fictional)",
            phone="042-000-0003",
            business_reg_no="000-00-00003",
        ),
        new_driver=DriverIn(operator_id=own, name="Test Driver Nine", phone="010-0000-0909"),
    )
    await provider.close()


SETUPS: dict[str, Callable[[], AbstractAsyncContextManager[ContractWorld]]] = {
    "mock": _mock_world,
}


@pytest.fixture(params=sorted(SETUPS))
async def world(
    request: pytest.FixtureRequest, seeded_database: str
) -> AsyncIterator[ContractWorld]:
    async with SETUPS[request.param]() as contract_world:
        yield contract_world
