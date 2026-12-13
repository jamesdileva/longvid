"""Web interface tests (roadmap 20): static serving + SPA fallback + precedence."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app


@pytest.fixture()
def web_client(tmp_path: Path, monkeypatch) -> TestClient:
    """App with web mode enabled against a minimal built-frontend fixture."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        "<html><head><title>LongVid</title></head><body>app-shell</body></html>",
        encoding="utf-8",
    )
    (dist / "assets" / "app.js").write_text("console.log('longvid')", encoding="utf-8")
    monkeypatch.setenv("LONGVID_WEB_ENABLED", "true")
    monkeypatch.setenv("LONGVID_WEB_DIST_DIR", str(dist))
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        yield client
    get_settings.cache_clear()


def test_root_serves_index_with_api_base_marker(web_client: TestClient) -> None:
    response = web_client.get("/")
    assert response.status_code == 200
    assert "app-shell" in response.text
    assert '<meta name="longvid-api-base" content="/api">' in response.text


def test_spa_fallback_serves_index_for_client_routes(web_client: TestClient) -> None:
    response = web_client.get("/projects/some-id")
    assert response.status_code == 200
    assert "app-shell" in response.text


def test_assets_served_statically(web_client: TestClient) -> None:
    response = web_client.get("/assets/app.js")
    assert response.status_code == 200
    assert "longvid" in response.text


def test_api_routes_take_precedence(web_client: TestClient) -> None:
    health = web_client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["database"] == "ok"

    missing = web_client.get("/api/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "Not Found"


def test_web_mode_off_by_default(client) -> None:
    response = client.get("/")
    assert response.status_code == 404
