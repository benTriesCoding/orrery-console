"""Turn every error into an application/problem+json response (RFC 9457, requirements 7.1).

- HTTP errors (404, 405, ...)      -> type "about:blank", title = status phrase
- Request validation errors (422)  -> type "urn:orrery:problem:validation" + errors[]
- AppError subclasses              -> their own status, title and type
- Provider errors (requirements 6.1 P-3)    -> 422 validation, 404 not found, 501 not supported
- NotImplementedError              -> 501 (e.g. the ExternalProvider stub)
- Anything unexpected (500)        -> handled in middleware.py; no internals leaked

Error bodies never echo the submitted values (NFR-PRIV-03).
"""

from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.context import get_request_id
from app.providers.errors import NotFoundError, NotSupportedError, ProviderValidationError
from app.schemas.problem import FieldError, Problem

PROBLEM_JSON = "application/problem+json"
PROBLEM_TYPE_PREFIX = "urn:orrery:problem:"
_LOCATIONS = {"body", "query", "path", "header", "cookie"}


class AppError(Exception):
    """Base class for errors the API reports on purpose. Subclass and set the three fields."""

    status: int = HTTPStatus.INTERNAL_SERVER_ERROR
    slug: str = "internal"
    title: str = "Internal server error"

    def __init__(self, detail: str | None = None, *, errors: list[FieldError] | None = None):
        super().__init__(detail or self.title)
        self.detail = detail
        self.errors = errors


class UnauthenticatedError(AppError):
    """No valid session: never logged in, logged out, or expired (FR-AUTH-03)."""

    status = HTTPStatus.UNAUTHORIZED
    slug = "unauthenticated"
    title = "Authentication required"


class ForbiddenError(AppError):
    """Logged in, but the role lacks the permission (FR-AUTH-05)."""

    status = HTTPStatus.FORBIDDEN
    slug = "forbidden"
    title = "Permission denied"


class RegionRequiredError(AppError):
    """A scoped endpoint was called without region_id and the user has no default region."""

    status = HTTPStatus.UNPROCESSABLE_ENTITY
    slug = "region-required"
    title = "Region required"


def problem_response(
    status: int,
    *,
    title: str | None = None,
    detail: str | None = None,
    slug: str | None = None,
    errors: list[FieldError] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    problem = Problem(
        type=f"{PROBLEM_TYPE_PREFIX}{slug}" if slug else "about:blank",
        title=title or HTTPStatus(status).phrase,
        status=status,
        detail=detail,
        errors=errors,
        request_id=get_request_id(),
    )
    return JSONResponse(
        problem.model_dump(exclude_none=True),
        status_code=status,
        media_type=PROBLEM_JSON,
        headers=dict(headers) if headers else None,
    )


def field_errors_from_pydantic(raw_errors: Sequence[Any]) -> list[FieldError]:
    """Convert Pydantic's error list to FieldError, dropping the submitted input values."""
    result: list[FieldError] = []
    for error in raw_errors:
        location = [str(part) for part in error.get("loc", ())]
        if len(location) > 1 and location[0] in _LOCATIONS:
            location = location[1:]
        context = error.get("ctx") or {}
        params = {
            key: value if isinstance(value, str | int | float | bool) else str(value)
            for key, value in context.items()
        }
        result.append(
            FieldError(
                field=".".join(location),
                message=str(error.get("msg", "")),
                code=error.get("type"),
                params=params or None,
            )
        )
    return result


async def _http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    phrase = HTTPStatus(exc.status_code).phrase
    detail = exc.detail if isinstance(exc.detail, str) and exc.detail != phrase else None
    return problem_response(exc.status_code, detail=detail, headers=exc.headers)


async def _validation_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    return problem_response(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        title="Validation failed",
        slug="validation",
        errors=field_errors_from_pydantic(exc.errors()),
    )


async def _app_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    return problem_response(
        exc.status, title=exc.title, detail=exc.detail, slug=exc.slug, errors=exc.errors
    )


async def _provider_validation_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ProviderValidationError)
    return problem_response(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        title="Validation failed",
        detail=exc.detail,
        slug="validation",
        errors=exc.errors,
    )


async def _not_found_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, NotFoundError)
    return problem_response(
        HTTPStatus.NOT_FOUND, detail=f"{exc.entity} not found", slug="not-found"
    )


async def _not_supported_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, NotSupportedError | NotImplementedError)
    detail = str(exc) or "This operation is not available"
    return problem_response(HTTPStatus.NOT_IMPLEMENTED, detail=detail, slug="not-supported")


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(ProviderValidationError, _provider_validation_handler)
    app.add_exception_handler(NotFoundError, _not_found_handler)
    app.add_exception_handler(NotSupportedError, _not_supported_handler)
    app.add_exception_handler(NotImplementedError, _not_supported_handler)
