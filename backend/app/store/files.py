"""Uploaded files kept by the console (NFR-SEC-05; operator licences, FR-FLEET-08; app
content images, FR-APP-01/02).

- Only PDF, PNG and JPEG are accepted, recognised by their first bytes (the "magic
  number"), never by the file name or the browser's content type; at most 5 MB.
  App content images accept only PNG and JPEG, at most 2 MB (IMAGE_KINDS, D-150).
- Each file is saved under a new random name in UPLOAD_DIR (default backend/data/uploads),
  outside anything the web server serves; the original name is not kept.
- The stored reference is "local:<32 hex digits>.<ext>". Only references of exactly that
  shape are opened, so a reference can never point outside UPLOAD_DIR.
- Files are served only by authorized endpoints (e.g. GET /operators/{id}/license), as
  downloads, so a browser never renders an uploaded file inside the console. The one
  exception is app content images, which the console shows: they are PNG or JPEG by their
  bytes (an image cannot run code), sent with nosniff so the browser never guesses another
  type (image_response).

Problems are 422 validation errors on the field "file" with codes file_type (image_type
for images) and file_too_large {max_mb}, which the UI translates like any other field
error.
"""

import re
import uuid
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from urllib.parse import quote

from fastapi import Response, UploadFile

from app.core.config import get_settings
from app.core.errors import AppError
from app.schemas.problem import FieldError

MAX_UPLOAD_MB = 5
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
LOCAL_PREFIX = "local:"
_REFERENCE = re.compile(r"^local:([0-9a-f]{32})\.(pdf|png|jpg)$")


@dataclass(frozen=True)
class FileKind:
    extension: str
    media_type: str
    signature: bytes


KINDS = (
    FileKind("pdf", "application/pdf", b"%PDF-"),
    FileKind("png", "image/png", b"\x89PNG\r\n\x1a\n"),
    FileKind("jpg", "image/jpeg", b"\xff\xd8\xff"),
)
_BY_EXTENSION = {kind.extension: kind for kind in KINDS}
IMAGE_KINDS = tuple(kind for kind in KINDS if kind.extension in ("png", "jpg"))
MAX_IMAGE_MB = 2


class UploadRejectedError(AppError):
    status = HTTPStatus.UNPROCESSABLE_ENTITY
    slug = "validation"
    title = "Validation failed"

    def __init__(self, code: str, message: str, **params: str | int | float | bool) -> None:
        error = FieldError(field="file", message=message, code=code, params=params or None)
        super().__init__(errors=[error])


@dataclass(frozen=True)
class StoredFile:
    content: bytes
    kind: FileKind


def detect_kind(content: bytes, kinds: tuple[FileKind, ...] = KINDS) -> FileKind | None:
    """The file's kind by its first bytes (PDF, PNG or JPEG); None for anything else."""
    return next((kind for kind in kinds if content.startswith(kind.signature)), None)


async def read_upload(upload: UploadFile) -> tuple[bytes, FileKind]:
    """The uploaded bytes and their kind; 422 if too large, empty or of another type."""
    content = await upload.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise UploadRejectedError(
            "file_too_large", f"Files can be at most {MAX_UPLOAD_MB} MB", max_mb=MAX_UPLOAD_MB
        )
    kind = detect_kind(content)
    if kind is None:
        raise UploadRejectedError("file_type", "Upload a PDF, JPG or PNG file")
    return content, kind


async def read_image(upload: UploadFile) -> tuple[bytes, FileKind]:
    """An uploaded PNG or JPEG of at most 2 MB; 422 (image_type, file_too_large) otherwise."""
    limit = MAX_IMAGE_MB * 1024 * 1024
    content = await upload.read(limit + 1)
    if len(content) > limit:
        raise UploadRejectedError(
            "file_too_large", f"Images can be at most {MAX_IMAGE_MB} MB", max_mb=MAX_IMAGE_MB
        )
    kind = detect_kind(content, IMAGE_KINDS)
    if kind is None:
        raise UploadRejectedError("image_type", "Upload a JPG or PNG image")
    return content, kind


def _folder() -> Path:
    folder = get_settings().upload_dir
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def save_upload(content: bytes, kind: FileKind) -> str:
    """Save under a new random name; returns the reference to store ("local:<id>.<ext>")."""
    name = f"{uuid.uuid4().hex}.{kind.extension}"
    (_folder() / name).write_bytes(content)
    return f"{LOCAL_PREFIX}{name}"


def _path(reference: str | None) -> tuple[Path, FileKind] | None:
    match = _REFERENCE.fullmatch(reference or "")
    if match is None:
        return None
    name = f"{match.group(1)}.{match.group(2)}"
    return get_settings().upload_dir / name, _BY_EXTENSION[match.group(2)]


def open_upload(reference: str | None) -> StoredFile | None:
    """The stored file for a reference, or None (no reference, not local, or missing)."""
    found = _path(reference)
    if found is None or not found[0].is_file():
        return None
    return StoredFile(found[0].read_bytes(), found[1])


def delete_upload(reference: str | None) -> None:
    """Remove a stored file (e.g. a replaced licence); unknown references are ignored."""
    found = _path(reference)
    if found is not None:
        found[0].unlink(missing_ok=True)


def download_response(stored: StoredFile, base_name: str) -> Response:
    """The file as a download: "<base_name>.<ext>" (UTF-8 name, plain ASCII fallback)."""
    safe = re.sub(r"[^\w\- ]+", "_", base_name).strip() or "file"
    filename = f"{safe}.{stored.kind.extension}"
    fallback = (
        f"{re.sub(r'[^A-Za-z0-9_-]+', '_', safe).strip('_') or 'file'}.{stored.kind.extension}"
    )
    disposition = f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}"
    return Response(
        content=stored.content,
        media_type=stored.kind.media_type,
        headers={"Content-Disposition": disposition, "Cache-Control": "no-store"},
    )


def image_response(stored: StoredFile) -> Response:
    """An image to show inside the console: inline, its real type, never sniffed.

    Only PNG and JPEG are ever shown (anything else is 404 to the caller); the browser
    revalidates on each view, since the same address shows a replaced image.
    """
    return Response(
        content=stored.content,
        media_type=stored.kind.media_type,
        headers={
            "Content-Disposition": f'inline; filename="image.{stored.kind.extension}"',
            "Cache-Control": "private, no-cache",
            "X-Content-Type-Options": "nosniff",
        },
    )
