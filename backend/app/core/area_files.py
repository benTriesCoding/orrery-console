"""Service areas as GeoJSON files (FR-MAP-03): what the console exports, and reading a file
someone uploads.

Export: a FeatureCollection with one Feature per area. Its properties are the area's id,
name (an object with one text per language), kind, description and visible_on_map; the
geometry is the area's Polygon or MultiPolygon. "Copy GeoJSON" on the Service areas page
copies one such Feature.

Import accepts the same, and also what other tools write: a single Feature, or a bare
Polygon or MultiPolygon. read_features() only reads the file's structure; the API decides
what each Feature becomes (app/api/area_import.py). Problems are field errors on "file":
geojson_invalid (not JSON, or not GeoJSON with polygons), no_areas, too_many_features {max}
and file_too_large {max_mb}.
"""

import json
from dataclasses import dataclass, field
from typing import Any

from app.schemas.network import ServiceArea
from app.schemas.problem import FieldError

MAX_FILE_MB = 2
MAX_FILE_BYTES = MAX_FILE_MB * 1024 * 1024
MAX_FEATURES = 100
GEOJSON_MEDIA_TYPE = "application/geo+json"
AREA_PROPERTIES = ("name", "kind", "description", "visible_on_map")
_POLYGONS = ("Polygon", "MultiPolygon")


class AreaFileError(Exception):
    """The file cannot be read as service areas; `error` says why (field "file")."""

    def __init__(self, code: str, message: str, **params: str | int | float | bool) -> None:
        super().__init__(message)
        self.error = FieldError(field="file", message=message, code=code, params=params or None)


@dataclass(frozen=True)
class AreaFeature:
    """One Feature of an uploaded file: the properties it has, and its geometry."""

    index: int
    area_id: str | None
    values: dict[str, Any] = field(default_factory=dict)


def area_feature(area: ServiceArea) -> dict[str, Any]:
    """One area as a GeoJSON Feature (export and "Copy GeoJSON")."""
    return {
        "type": "Feature",
        "properties": {
            "id": area.id,
            "name": area.name,
            "kind": area.kind.value,
            "description": area.description,
            "visible_on_map": area.visible_on_map,
        },
        "geometry": area.geometry.model_dump(mode="json"),
    }


def feature_collection(areas: list[ServiceArea]) -> bytes:
    """The areas as a GeoJSON file (UTF-8, names in every language as written)."""
    document = {"type": "FeatureCollection", "features": [area_feature(a) for a in areas]}
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _invalid(message: str) -> AreaFileError:
    return AreaFileError("geojson_invalid", message)


def read_features(content: bytes) -> list[AreaFeature]:
    """The areas in an uploaded GeoJSON file, in file order (AreaFileError if unreadable)."""
    if len(content) > MAX_FILE_BYTES:
        raise AreaFileError(
            "file_too_large", f"Files can be at most {MAX_FILE_MB} MB", max_mb=MAX_FILE_MB
        )
    try:
        document = json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _invalid("The file is not JSON") from exc
    if not isinstance(document, dict):
        raise _invalid("The file is not GeoJSON")
    kind = document.get("type")
    if kind == "FeatureCollection":
        features = document.get("features")
        if not isinstance(features, list):
            raise _invalid("A FeatureCollection needs a list of features")
    elif kind == "Feature":
        features = [document]
    elif kind in _POLYGONS:
        features = [{"type": "Feature", "properties": {}, "geometry": document}]
    else:
        raise _invalid("Use a FeatureCollection, a Feature, a Polygon or a MultiPolygon")
    if not features:
        raise AreaFileError("no_areas", "The file has no areas")
    if len(features) > MAX_FEATURES:
        raise AreaFileError(
            "too_many_features", f"At most {MAX_FEATURES} areas per file", max=MAX_FEATURES
        )
    result = []
    for index, feature in enumerate(features):
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise _invalid(f"Item {index + 1} is not a Feature")
        properties = feature.get("properties") or {}
        geometry = feature.get("geometry")
        if not isinstance(properties, dict):
            raise _invalid(f"The properties of item {index + 1} are not an object")
        if not isinstance(geometry, dict) or geometry.get("type") not in _POLYGONS:
            raise _invalid(f"Item {index + 1} is not a Polygon or MultiPolygon")
        values = {key: properties[key] for key in AREA_PROPERTIES if key in properties}
        values["geometry"] = geometry
        area_id = properties.get("id")
        result.append(
            AreaFeature(index, area_id if isinstance(area_id, str) and area_id else None, values)
        )
    return result
