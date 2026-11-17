"""Errors every provider raises (requirements 6.1 P-3). The API maps them to HTTP responses:

ProviderValidationError -> 422, NotFoundError -> 404, NotSupportedError -> 501.
"""

from app.schemas.problem import FieldError


class ProviderError(Exception):
    """Base class for all provider errors."""


class ProviderValidationError(ProviderError):
    """The data broke a rule the provider checks (e.g. a plate already in use)."""

    def __init__(self, errors: list[FieldError], detail: str | None = None) -> None:
        super().__init__(detail or "validation failed")
        self.errors = errors
        self.detail = detail

    @classmethod
    def for_field(
        cls, field: str, message: str, code: str, **params: str | int | float | bool
    ) -> "ProviderValidationError":
        """Shortcut for a single invalid field."""
        error = FieldError(field=field, message=message, code=code, params=params or None)
        return cls([error])


class NotFoundError(ProviderError):
    """The entity does not exist, or is outside the caller's scope (both look the same)."""

    def __init__(self, entity: str, entity_id: str) -> None:
        super().__init__(f"{entity} {entity_id} not found")
        self.entity = entity
        self.entity_id = entity_id


class NotSupportedError(ProviderError):
    """The connected system cannot do this operation (see capabilities())."""

    def __init__(self, operation: str) -> None:
        super().__init__(f"{operation} is not supported by this provider")
        self.operation = operation
