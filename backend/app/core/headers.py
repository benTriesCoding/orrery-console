"""Security headers on every HTTP response (NFR-SEC-07).

- Content-Security-Policy: the browser may load only this site's own files, plus
  map tiles from the configured tile host (MAP_TILE_URL). No embedding in frames.
- X-Content-Type-Options: nosniff (files are only used as the type they declare).
- X-Frame-Options: DENY (the older form of frame-ancestors 'none', for old browsers).
- Referrer-Policy: same-origin (addresses are never sent to other sites).

/docs (Swagger UI) loads its script and stylesheet from the jsdelivr CDN and runs
one inline script, so its pages get a policy that allows exactly that. It is a
developer tool; every other response gets the strict app_policy(). In Docker
(Phase 7) nginx serves the frontend files and must send the same app_policy().
"""

from urllib.parse import urlsplit

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

DOCS_PREFIX = "/docs"
_SWAGGER_CDN = "https://cdn.jsdelivr.net"
_SWAGGER_FAVICON_HOST = "https://fastapi.tiangolo.com"


def tile_source(tile_url: str) -> str | None:
    """CSP source for a tile URL template: "https://{s}.tile.example.org/{z}/..."
    becomes "https://*.tile.example.org". None if the URL has no usable host."""
    parts = urlsplit(tile_url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    host = parts.netloc.replace("{s}", "*")
    if "{" in host or "}" in host:
        return None
    return f"{parts.scheme}://{host}"


def _join(directives: dict[str, list[str]]) -> str:
    return "; ".join(f"{name} {' '.join(values)}" for name, values in directives.items())


def app_policy(tile_url: str) -> str:
    """The console's policy. 'unsafe-inline' styles: Ant Design and Leaflet set inline styles."""
    images = ["'self'", "data:"]
    source = tile_source(tile_url)
    if source:
        images.append(source)
    return _join(
        {
            "default-src": ["'self'"],
            "script-src": ["'self'"],
            "style-src": ["'self'", "'unsafe-inline'"],
            "img-src": images,
            "font-src": ["'self'"],
            "connect-src": ["'self'"],  # API and WebSocket on the same origin (D-006)
            "object-src": ["'none'"],
            "base-uri": ["'self'"],
            "form-action": ["'self'"],
            "frame-ancestors": ["'none'"],
        }
    )


def docs_policy() -> str:
    return _join(
        {
            "default-src": ["'self'"],
            "script-src": ["'self'", "'unsafe-inline'", _SWAGGER_CDN],
            "style-src": ["'self'", "'unsafe-inline'", _SWAGGER_CDN],
            "img-src": ["'self'", "data:", _SWAGGER_FAVICON_HOST],
            "connect-src": ["'self'"],
            "object-src": ["'none'"],
            "base-uri": ["'self'"],
            "frame-ancestors": ["'none'"],
        }
    )


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp, *, tile_url: str) -> None:
        self.app = app
        self._app_policy = app_policy(tile_url)
        self._docs_policy = docs_policy()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        is_docs = scope["path"] == DOCS_PREFIX or scope["path"].startswith(DOCS_PREFIX + "/")
        policy = self._docs_policy if is_docs else self._app_policy

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("Content-Security-Policy", policy)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Referrer-Policy", "same-origin")
            await send(message)

        await self.app(scope, receive, send_with_headers)
