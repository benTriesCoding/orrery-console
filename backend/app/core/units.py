"""Unit conversion (requirements 5.1, NFR-I18N-05).

The API stores and sends metres, seconds and metres per second. These helpers
convert to a region's display unit (km or mi) for server-side output such as
Excel exports; the frontend does the same conversion for the screen.
"""

from app.schemas.enums import DistanceUnit, FuelEfficiencyUnit

METRES_PER_KM = 1000.0
METRES_PER_MILE = 1609.344
LITRES_PER_US_GALLON = 3.785411784
KM_PER_L_PER_MPG = (METRES_PER_MILE / METRES_PER_KM) / LITRES_PER_US_GALLON  # ~0.425144


def metres_to(distance_m: float, unit: DistanceUnit) -> float:
    """Metres -> kilometres or miles."""
    if unit == DistanceUnit.MI:
        return distance_m / METRES_PER_MILE
    return distance_m / METRES_PER_KM


def to_metres(distance: float, unit: DistanceUnit) -> float:
    """Kilometres or miles -> metres."""
    if unit == DistanceUnit.MI:
        return distance * METRES_PER_MILE
    return distance * METRES_PER_KM


def speed_to(speed_mps: float, unit: DistanceUnit) -> float:
    """Metres per second -> km/h or mph."""
    return metres_to(speed_mps * 3600, unit)


def seconds_to_minutes(duration_s: float) -> float:
    return duration_s / 60


def convert_fuel_efficiency(
    value: float, from_unit: FuelEfficiencyUnit, to_unit: FuelEfficiencyUnit
) -> float:
    """Convert between km/L and mpg (US). Other units only convert to themselves.

    km/kWh and km/kg measure a different energy source, so converting them to
    km/L or mpg is meaningless and raises ValueError.
    """
    if from_unit == to_unit:
        return value
    if from_unit == FuelEfficiencyUnit.KM_PER_L and to_unit == FuelEfficiencyUnit.MPG:
        return value / KM_PER_L_PER_MPG
    if from_unit == FuelEfficiencyUnit.MPG and to_unit == FuelEfficiencyUnit.KM_PER_L:
        return value * KM_PER_L_PER_MPG
    raise ValueError(f"cannot convert fuel efficiency from {from_unit} to {to_unit}")
