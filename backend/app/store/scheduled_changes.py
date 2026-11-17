"""Scheduled changes in the console store (FR-ADM-01): rows <-> the API schema."""

from collections.abc import Mapping

from app.schemas.admin import ScheduledChange
from app.store.models import ScheduledChangeRow

_FIELDS = (
    "id",
    "region_id",
    "created_at",
    "updated_at",
    "external_ref",
    "change_type",
    "file_name",
    "apply_at",
    "reason",
    "status",
    "created_by",
    "applied_at",
    "failure",
    "summary",
)


def change_schema(row: ScheduledChangeRow, names: Mapping[str, str]) -> ScheduledChange:
    """The API view of a row; `names` maps console user IDs to display names."""
    values = {field: getattr(row, field) for field in _FIELDS}
    return ScheduledChange.model_validate(
        {**values, "summary": row.summary or {}, "created_by_name": names.get(row.created_by or "")}
    )
