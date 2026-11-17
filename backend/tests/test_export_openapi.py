"""docs/openapi.json export (PLAN 7.6)."""

import json
from pathlib import Path

from app.export_openapi import export


def test_export_writes_the_api_document(tmp_path: Path) -> None:
    target = tmp_path / "openapi.json"

    paths = export(target)

    raw = target.read_bytes()
    assert b"\r\n" not in raw and raw.endswith(b"}\n")
    document = json.loads(raw.decode("utf-8"))
    assert len(document["paths"]) == paths
    assert "/api/v1/health" in document["paths"]
    assert "LiveMessage" in document["components"]["schemas"]  # the WebSocket messages
