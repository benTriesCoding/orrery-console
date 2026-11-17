"""nginx (Docker) sends the same security headers as the API (NFR-SEC-07, D-038, PLAN 7.2).

In Docker, nginx serves the console's own files. Its headers come from
frontend/nginx/security-headers.conf.template, completed at container start by
40-orrery-security-headers.sh with the map tile host from MAP_TILE_URL. These tests
fail if that template, that script or nginx's site configuration drift away from
app_policy() and the API's other headers.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest

from app.core.config import REPO_ROOT, get_settings
from app.core.headers import app_policy, tile_source

NGINX_DIR = REPO_ROOT / "frontend" / "nginx"
TEMPLATE = NGINX_DIR / "security-headers.conf.template"
SCRIPT = NGINX_DIR / "40-orrery-security-headers.sh"
SITE = NGINX_DIR / "default.conf"
SNIPPET_INCLUDE = "include /etc/nginx/orrery/security-headers.conf;"
PLACEHOLDER = "@TILE_SOURCE@"

TILE_URLS = [
    "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    "https://{s}.tile.example.org/{z}/{x}/{y}.png",
    "http://localhost:8080/tiles/{z}/{x}/{y}.png",
    "HTTPS://Tiles.Example.com/{z}/{x}/{y}.png?key=abc",
    "https://{z}.bad.example/{x}.png",
    "not a url",
    "",
]


def _headers(conf: str) -> dict[str, str]:
    """The add_header lines of an nginx snippet, by lower-case header name."""
    found = re.findall(r'^add_header\s+(\S+)\s+"([^"]*)"\s+always;$', conf, flags=re.MULTILINE)
    return {name.lower(): value for name, value in found}


def _render(url: str) -> dict[str, str]:
    """The template completed for one tile URL, the way the script is meant to do it."""
    source = tile_source(url)
    conf = TEMPLATE.read_text(encoding="utf-8").replace(PLACEHOLDER, f" {source}" if source else "")
    return _headers(conf)


def test_template_has_the_four_headers_and_one_placeholder() -> None:
    text = TEMPLATE.read_text(encoding="utf-8")

    assert text.count(PLACEHOLDER) == 1
    assert set(_headers(text)) == {
        "content-security-policy",
        "x-content-type-options",
        "x-frame-options",
        "referrer-policy",
    }


@pytest.mark.parametrize("url", TILE_URLS, ids=[f"url{i}" for i in range(len(TILE_URLS))])
def test_template_policy_equals_app_policy(url: str) -> None:
    assert _render(url)["content-security-policy"] == app_policy(url)


async def test_template_headers_equal_the_api_headers(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get("/api/v1/health")

    for name, value in _render(get_settings().map_tile_url).items():
        assert response.headers[name] == value, name


def test_every_location_serving_files_sends_the_headers() -> None:
    # add_header inside a location replaces the inherited ones, so each location that
    # serves files (try_files) must include the snippet itself.
    blocks = re.findall(
        r"^\s*location\s+([^{\s]+)\s*\{([^}]*)\}",
        SITE.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    serving = [(path, body) for path, body in blocks if "try_files" in body]

    assert {path for path, _ in serving} == {"/assets/", "/"}
    for path, body in serving:
        assert SNIPPET_INCLUDE in body, path


@pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX sh (runs in Docker)")
def test_script_writes_the_same_policy(tmp_path: Path) -> None:
    target = tmp_path / "security-headers.conf"
    sh = shutil.which("sh")
    assert sh is not None
    for url in TILE_URLS:
        env = {
            **os.environ,
            "MAP_TILE_URL": url,
            "ORRERY_HEADERS_TEMPLATE": str(TEMPLATE),
            "ORRERY_HEADERS_FILE": str(target),
        }
        subprocess.run([sh, str(SCRIPT)], env=env, check=True, capture_output=True)
        # An empty MAP_TILE_URL means "use the default", as in the API's settings.
        expected = app_policy(url or get_settings().map_tile_url)

        assert _headers(target.read_text(encoding="utf-8")) == {
            **_render(url),
            "content-security-policy": expected,
        }, url
