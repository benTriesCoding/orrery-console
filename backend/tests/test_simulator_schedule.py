"""Vehicle status from the weekly schedule (Phase 4.3, FR-SIM-07)."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from simulator.kinds import BlockKind, LiveStatus
from simulator.schedule import VehicleSchedule, status_for_kind
from simulator.world import SimBlock
from tests.sim_helpers import demo_world

SEOUL = ZoneInfo("Asia/Seoul")


def local(day: int, hour: int, minute: int = 0) -> datetime:
    """2026-10-<day> hour:minute in Seoul, as UTC. Day 5 is a Monday, day 10 a Saturday."""
    return datetime(2026, 10, day, hour, minute, tzinfo=SEOUL).astimezone(UTC)


def schedule_of(name: str) -> VehicleSchedule:
    vehicle = next(v for v in demo_world().vehicles if v.name == name)
    return VehicleSchedule(vehicle.blocks, "Asia/Seoul")


@pytest.mark.parametrize(
    ("hour", "minute", "expected"),
    [
        (5, 0, LiveStatus.OFFLINE),  # before the day starts
        (6, 10, LiveStatus.IDLE),  # prep 06:00-06:30
        (8, 0, LiveStatus.IN_SERVICE),
        (11, 30, LiveStatus.ON_BREAK),  # DJ01's lunch 11:00-12:00
        (12, 0, LiveStatus.IN_SERVICE),  # a block starts exactly at its start time
        (17, 15, LiveStatus.ON_BREAK),  # evening break 17:00-17:30
        (21, 45, LiveStatus.IDLE),  # wrap-up 21:30-22:00
        (22, 0, LiveStatus.OFFLINE),
    ],
)
def test_dj01_status_through_a_monday(hour: int, minute: int, expected: LiveStatus) -> None:
    assert schedule_of("DJ01").status_at(local(5, hour, minute)) == expected


def test_breaks_are_staggered_between_vehicles() -> None:
    at = local(5, 11, 15)

    statuses = [schedule_of(f"DJ0{i}").status_at(at) for i in range(1, 7)]

    assert statuses.count(LiveStatus.ON_BREAK) == 1  # only DJ01 rests at 11:15
    assert statuses.count(LiveStatus.IN_SERVICE) == 5


def test_weekend_rest_and_the_unscheduled_test_vehicle_are_offline() -> None:
    saturday_noon = local(10, 12)

    assert schedule_of("DJ05").status_at(saturday_noon) == LiveStatus.OFFLINE
    assert schedule_of("DJ01").status_at(local(10, 9)) == LiveStatus.IN_SERVICE
    test_vehicle = schedule_of("DJ-T")
    assert not test_vehicle.has_blocks
    assert test_vehicle.status_at(saturday_noon) == LiveStatus.OFFLINE
    assert test_vehicle.next_change(saturday_noon) is None


def test_reserved_service_counts_as_in_service_without_a_status_change() -> None:
    dj06 = schedule_of("DJ06")  # lunch 13:30-14:30, reserved 15:00-16:30, evening break 18:40

    assert dj06.status_at(local(5, 15, 30)) == LiveStatus.IN_SERVICE
    assert dj06.next_change(local(5, 14, 0)) == local(5, 14, 30)  # break -> service
    assert dj06.next_change(local(5, 15, 30)) == local(5, 18, 40)  # 16:30 is no change


def test_next_change_finds_the_following_boundary() -> None:
    dj01 = schedule_of("DJ01")

    assert dj01.next_change(local(5, 5)) == local(5, 6)  # offline -> idle
    assert dj01.next_change(local(5, 6)) == local(5, 6, 30)  # idle -> in service
    assert dj01.next_change(local(5, 8)) == local(5, 11)  # -> lunch break
    assert dj01.next_change(local(5, 23)) == local(6, 6)  # overnight -> next morning
    assert dj01.next_change(local(9, 23)) == local(10, 6)  # Friday night -> Saturday


def test_a_block_past_midnight_belongs_to_the_previous_service_day() -> None:
    late = VehicleSchedule([SimBlock.from_hhmm(0, "22:00", "25:00", "in_service")], "Asia/Seoul")

    assert late.status_at(local(6, 0, 30)) == LiveStatus.IN_SERVICE  # Tuesday 00:30
    assert late.status_at(local(6, 1, 0)) == LiveStatus.OFFLINE
    assert late.next_change(local(5, 23)) == local(6, 1)


def test_service_seconds_exclude_breaks_and_prep() -> None:
    dj01 = schedule_of("DJ01")
    monday = local(5, 0)

    # 06:30-11:00, 12:00-17:00 and 17:30-21:30 = 13.5 hours
    assert dj01.service_seconds(monday, monday + timedelta(days=1)) == 13.5 * 3600
    assert dj01.service_seconds(local(5, 10), local(5, 12, 30)) == 1.5 * 3600
    assert schedule_of("DJ05").service_seconds(local(10, 0), local(12, 0)) == 0


def test_every_block_kind_has_a_status() -> None:
    assert {status_for_kind(kind) for kind in BlockKind} == {
        LiveStatus.IN_SERVICE,
        LiveStatus.ON_BREAK,
        LiveStatus.IDLE,
    }
