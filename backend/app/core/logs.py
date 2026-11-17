"""Structured JSON logging (NFR-OBS-01).

Every log line is one JSON object with a UTC timestamp, level, logger name,
message, and - inside a request - the request ID and user ID.

Privacy rule (NFR-PRIV-03): never pass names, phone numbers, emails, request
bodies or query strings to a logger. Log IDs and counts only.
"""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from app.core.context import get_request_context

# Attributes every LogRecord has; anything else was passed with extra={...}.
_STANDARD_ATTRS = set(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {
    "message",
    "asctime",
    "color_message",  # uvicorn adds a coloured copy of the message; drop it
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=UTC)
        payload: dict[str, Any] = {
            "ts": timestamp.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        context = get_request_context()
        if context is not None:
            payload["request_id"] = context.request_id
            if context.user_id is not None:
                payload["user_id"] = context.user_id
        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str) -> None:
    """Send all logs (ours and uvicorn's) to stdout as JSON. Safe to call twice."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)

    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True

    # Our middleware writes one "request" line per request, so uvicorn's own
    # access log would only duplicate it.
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.handlers.clear()
    access_logger.propagate = False
    access_logger.disabled = True

    # These libraries log data we must never write (NFR-PRIV-03), even at LOG_LEVEL=DEBUG:
    # httpx/httpcore log full URLs with query strings; aiosqlite logs every SQL
    # statement with its bound values (tokens, password hashes, contact data).
    for name in ("httpx", "httpcore", "aiosqlite"):
        logging.getLogger(name).setLevel(logging.WARNING)
