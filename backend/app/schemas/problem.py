"""Error body for every failed request: application/problem+json (RFC 9457, requirements 7.1)."""

from pydantic import BaseModel, Field


class FieldError(BaseModel):
    """One invalid field. The frontend shows it next to the matching form input."""

    field: str = Field(description="Dotted path of the invalid field, e.g. 'plate_number'")
    message: str = Field(description="English fallback message")
    code: str | None = Field(
        default=None, description="Machine-readable key the frontend translates (NFR-I18N-08)"
    )
    params: dict[str, str | int | float | bool] | None = Field(
        default=None, description="Values for the translated message, e.g. {'min_length': 10}"
    )


class Problem(BaseModel):
    """RFC 9457 problem details, plus field errors and the request ID."""

    type: str = Field(default="about:blank", description="URI identifying the problem type")
    title: str = Field(description="Short, human-readable summary of the problem type")
    status: int = Field(description="HTTP status code")
    detail: str | None = Field(default=None, description="Explanation of this occurrence")
    errors: list[FieldError] | None = Field(default=None, description="Field-level errors")
    request_id: str | None = Field(default=None, description="Quote this when reporting a bug")
