"""Names in several languages typed in the console (service areas, stops; FR-MAP-01, 07).

A name may only use the console's languages (code enum on the field), and must have the
region's own language when the console offers it (code missing on <field>.<language>).
Optional texts such as a stop's direction label only get the first check.
"""

from app.core.config import SUPPORTED_LOCALES
from app.schemas.problem import FieldError
from app.schemas.region import Region


def name_problem(
    name: dict[str, str], region: Region, field: str = "name", *, required: bool = True
) -> FieldError | None:
    """What is wrong with a name in this region, or None."""
    unknown = sorted(set(name) - set(SUPPORTED_LOCALES))
    if unknown:
        allowed = ", ".join(SUPPORTED_LOCALES)
        return FieldError(
            field=field,
            message=f"Use the languages {allowed}",
            code="enum",
            params={"allowed": allowed},
        )
    own = region.default_locale
    if required and own in SUPPORTED_LOCALES and own not in name:
        return FieldError(field=f"{field}.{own}", message="Required", code="missing")
    return None
