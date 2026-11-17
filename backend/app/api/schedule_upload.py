"""Reading an uploaded schedule file for an operator (FR-OPS-04): used by POST
/schedules/check (the preview) and POST /scheduled-changes (registering it).

The file's vehicles are matched by name to the operator's vehicles (operator accounts never
get here: uploading needs operations.edit). Problems are 422 field errors: on "file" for the
file itself, rows.<Excel row>.<column> for its rows (at most MAX_ERRORS, in row order).
"""

from pathlib import PurePath

from fastapi import UploadFile

from app.core.schedule_files import MAX_FILE_BYTES, ScheduleFileError, check_rows, read_rows
from app.export.xlsx import collect_rows
from app.providers.base import DispatchProvider
from app.providers.errors import ProviderValidationError
from app.schemas.admin import SchedulePreview, SchedulePreviewBlock
from app.schemas.operations import ScheduleBlockIn, ScheduleIn
from app.schemas.query import Query, RegionScope

MAX_ERRORS = 50


async def operator_vehicles(
    provider: DispatchProvider, scope: RegionScope, operator_id: str
) -> dict[str, str]:
    """The operator's vehicles, display name -> ID (404 if the operator is not in scope)."""
    operator = await provider.get_operator(scope, operator_id)
    vehicles = await collect_rows(
        lambda q: provider.list_vehicles(scope, q), Query(filters={"operator_id": operator.id})
    )
    return {vehicle.display_name: vehicle.id for vehicle in vehicles}


async def check_schedule_file(
    provider: DispatchProvider, scope: RegionScope, operator_id: str, upload: UploadFile
) -> SchedulePreview:
    """The checked file as a preview, or ProviderValidationError with every problem."""
    vehicles = await operator_vehicles(provider, scope, operator_id)
    content = await upload.read(MAX_FILE_BYTES + 1)
    file_name = PurePath(upload.filename or "schedule.xlsx").name
    try:
        rows = read_rows(content)
    except ScheduleFileError as exc:
        raise ProviderValidationError([exc.error]) from exc
    blocks, errors = check_rows(rows, set(vehicles))
    if errors:
        raise ProviderValidationError(errors[:MAX_ERRORS])
    return SchedulePreview(
        file_name=file_name,
        operator_id=operator_id,
        vehicles=len({block.vehicle for block in blocks}),
        blocks=[
            SchedulePreviewBlock(
                row=block.row,
                vehicle_id=vehicles[block.vehicle],
                vehicle_name=block.vehicle,
                weekday=block.weekday,
                start_time=block.start,
                end_time=block.end,
                kind=block.kind,
            )
            for block in blocks
        ],
    )


def schedule_in(preview: SchedulePreview, effective_from: object) -> ScheduleIn:
    """The provider's input for a checked file, in effect from `effective_from`."""
    return ScheduleIn.model_validate(
        {
            "operator_id": preview.operator_id,
            "effective_from": effective_from,
            "source_file_name": preview.file_name,
            "blocks": [
                ScheduleBlockIn(
                    vehicle_id=block.vehicle_id,
                    weekday=block.weekday,
                    start_time=block.start_time,
                    end_time=block.end_time,
                    kind=block.kind,
                ).model_dump()
                for block in preview.blocks
            ],
        }
    )
