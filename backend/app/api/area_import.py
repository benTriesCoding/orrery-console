"""What an uploaded GeoJSON file does to a region's service areas (FR-MAP-03).

Used by POST /service-areas/import (and, from 11.5, by scheduled changes of service areas).
Each Feature of the file (app/core/area_files.py) becomes an AreaImportItem:
- its properties.id is an area of the region: "update" that area; properties the Feature
  leaves out keep the area's values;
- otherwise "create" a new area (an unknown id is ignored); left-out properties get
  defaults: the name "<file name> <n>" in the region's language, kind "other", no
  description, shown on the map.
A name given as plain text is the name in the region's language.

Every Feature is checked like an area saved in the console (the schema, the name's
languages, the polygon, app/core/geometry.py); all problems come back together as field
errors named features.<index>.<field> (at most MAX_ERRORS), and nothing is changed unless
every Feature is valid.
"""

from typing import Any

from pydantic import ValidationError

from app.api.area_rules import name_problem
from app.core.area_files import AreaFeature
from app.core.config import SUPPORTED_LOCALES
from app.core.errors import field_errors_from_pydantic
from app.core.geometry import problems as geometry_problem
from app.providers.errors import ProviderValidationError
from app.schemas.enums import AreaKind
from app.schemas.network import AreaImportItem, ServiceArea, ServiceAreaIn
from app.schemas.problem import FieldError
from app.schemas.region import Region

MAX_ERRORS = 20


def _region_language(region: Region) -> str:
    own = region.default_locale
    return own if own in SUPPORTED_LOCALES else SUPPORTED_LOCALES[0]


def _defaults(region: Region, file_stem: str, number: int) -> dict[str, Any]:
    return {
        "name": {_region_language(region): f"{file_stem} {number}"[:200]},
        "kind": AreaKind.OTHER.value,
        "description": None,
        "visible_on_map": True,
    }


def prepare_import(
    features: list[AreaFeature],
    *,
    file_stem: str,
    region: Region,
    existing: dict[str, ServiceArea],
) -> list[AreaImportItem]:
    """The import plan for the file's Features (ProviderValidationError if any is invalid)."""
    items: list[AreaImportItem] = []
    errors: list[FieldError] = []
    for feature in features:
        prefix = f"features.{feature.index}"
        stored = existing.get(feature.area_id or "")
        if stored is not None:
            base = stored.model_dump(mode="json", include=set(ServiceAreaIn.model_fields))
        else:
            base = _defaults(region, file_stem, feature.index + 1)
        values = {**base, **feature.values}
        if isinstance(values.get("name"), str):
            values["name"] = {_region_language(region): values["name"]}
        try:
            area = ServiceAreaIn.model_validate(values)
        except ValidationError as exc:
            for error in field_errors_from_pydantic(exc.errors()):
                errors.append(error.model_copy(update={"field": f"{prefix}.{error.field}"}))
            continue
        problem = name_problem(area.name, region, field=f"{prefix}.name") or geometry_problem(
            area.geometry, field=f"{prefix}.geometry"
        )
        if problem is not None:
            errors.append(problem)
            continue
        items.append(
            AreaImportItem(
                index=feature.index,
                action="update" if stored is not None else "create",
                area_id=stored.id if stored is not None else None,
                area=area,
            )
        )
    if errors:
        raise ProviderValidationError(errors[:MAX_ERRORS])
    return items
