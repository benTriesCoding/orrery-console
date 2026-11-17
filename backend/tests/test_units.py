"""Unit conversion (NFR-I18N-05)."""

import pytest

from app.core.units import (
    convert_fuel_efficiency,
    metres_to,
    seconds_to_minutes,
    speed_to,
    to_metres,
)
from app.schemas.enums import DistanceUnit, FuelEfficiencyUnit


def test_metres_to_km_and_miles() -> None:
    assert metres_to(1500, DistanceUnit.KM) == pytest.approx(1.5)
    assert metres_to(1609.344, DistanceUnit.MI) == pytest.approx(1.0)
    assert metres_to(0, DistanceUnit.MI) == 0


def test_round_trip_to_metres() -> None:
    for unit in DistanceUnit:
        assert to_metres(metres_to(12_345, unit), unit) == pytest.approx(12_345)


def test_speed() -> None:
    assert speed_to(10, DistanceUnit.KM) == pytest.approx(36.0)  # 10 m/s = 36 km/h
    assert speed_to(10, DistanceUnit.MI) == pytest.approx(22.369, rel=1e-4)


def test_seconds_to_minutes() -> None:
    assert seconds_to_minutes(3600) == 60


def test_fuel_efficiency_km_per_l_and_mpg() -> None:
    mpg = convert_fuel_efficiency(10, FuelEfficiencyUnit.KM_PER_L, FuelEfficiencyUnit.MPG)
    assert mpg == pytest.approx(23.521, rel=1e-4)
    back = convert_fuel_efficiency(mpg, FuelEfficiencyUnit.MPG, FuelEfficiencyUnit.KM_PER_L)
    assert back == pytest.approx(10)


def test_fuel_efficiency_same_unit_and_incompatible() -> None:
    same = convert_fuel_efficiency(
        1.2, FuelEfficiencyUnit.KM_PER_KWH, FuelEfficiencyUnit.KM_PER_KWH
    )
    assert same == 1.2
    with pytest.raises(ValueError):
        convert_fuel_efficiency(1.2, FuelEfficiencyUnit.KM_PER_KWH, FuelEfficiencyUnit.MPG)
