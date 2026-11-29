from __future__ import annotations

import io
import json
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.ingestion.tiler import read_scene
from tests.conftest import write_scene


@pytest.fixture
def client(services, settings, monkeypatch):
    import app.main as api
    monkeypatch.setattr(api, "services", services)
    monkeypatch.setattr(api, "settings", settings)
    return TestClient(api.app)


def png_bytes():
    out = io.BytesIO()
    Image.fromarray(np.random.default_rng(7).integers(0, 240, (64, 64, 3), dtype=np.uint8)).save(out, format="PNG")
    return out.getvalue()


def test_upload_catalog_search_preview_and_download(client, services):
    content = png_bytes()
    uploaded = client.post("/api/ingest/upload", files={"file": ("forest.png", content, "image/png")})
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["files_indexed"] == 1
    duplicate = client.post("/api/ingest/upload", files={"file": ("forest.png", content, "image/png")})
    assert duplicate.json()["duplicates"] == 1
    page = client.get("/api/catalog?limit=1").json()
    assert page["total"] == page["library_total"] == 1
    scene = page["items"][0]
    assert scene["bounds"] == [] and scene["acquisition_date"] is None
    assert client.get(scene["preview_path"]).headers["content-type"] == "image/png"
    download = client.get(
        f'/api/scene/{scene["scene_id"]}/download',
        headers={"Origin": "http://localhost:5173"},
    )
    assert download.content == content
    assert download.headers["access-control-expose-headers"] == "Content-Disposition"
    results = client.post("/api/search/text/detailed", json={"query": "forest"}).json()
    assert results["method"] == "metadata"
    assert results["results"][0]["scene_id"] == scene["scene_id"]
    assert client.post("/api/search/text", json={"query": "zqxunmatched"}).json() == []
    assert client.post("/api/search/text", json={"query": "forest", "date_end": "2026-12-31"}).json() == []
    assert client.post("/api/search/text", json={"query": "forest", "bbox": [1, 1, 2, 2]}).json() == []
    assert client.post("/api/search/similar", json={"scene_id": scene["scene_id"]}).json() == []
    image_results = client.post("/api/search/upload", files={"file": ("query.png", content, "image/png")})
    assert image_results.status_code == 200
    assert image_results.json()[0]["scene_id"] == scene["scene_id"]
    assert client.get("/api/catalog?offset=1").json()["items"] == []
    assert client.get("/api/catalog?q=absent").json()["total"] == 0
    assert client.get("/api/health").json()["capabilities"]["temporal_scenes"] == 0


def test_public_demo_allows_browsing_and_search_but_blocks_writes(client, monkeypatch):
    import app.main as api
    monkeypatch.delenv("GEOSEARCH_PRIVATE_OWNER_EMAIL", raising=False)
    monkeypatch.setattr(api, "PUBLIC_READ_ONLY", True)

    assert client.get("/api/catalog").status_code == 200
    assert client.post("/api/search/text/detailed", json={"query": "forest"}).status_code == 200
    assert client.get("/api/clusters").status_code == 200
    assert client.post("/api/ingest/upload", files={"file": ("sample.png", b"image", "image/png")}).status_code == 403
    assert client.post("/api/auth/register", json={"username": "demo", "password": "password123"}).status_code == 403
    assert client.get("/api/review-queue").status_code == 403
    assert client.get("/api/docs").status_code == 403
    assert client.post("/ingest/scene", json={"source_path": "private-path"}).status_code == 403


def test_private_workspace_restricts_api_to_owner_google_token(client, monkeypatch):
    from app.auth import create_token
    import app.main as api

    monkeypatch.setattr(api, "PUBLIC_READ_ONLY", True)
    monkeypatch.setenv("GEOSEARCH_PRIVATE_OWNER_EMAIL", "owner@example.com")

    assert client.get("/api/auth/config").status_code == 200
    anonymous_catalog = client.get(
        "/api/catalog",
        headers={"Origin": "http://localhost:5173"},
    )
    assert anonymous_catalog.status_code == 401
    assert (
        anonymous_catalog.headers["access-control-allow-origin"]
        == "http://localhost:5173"
    )
    assert client.get("/api/integrations").status_code == 401
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.post(
        "/api/auth/register",
        json={"username": "anonymous", "password": "password123"},
    ).status_code == 401

    owner_token = create_token("google-owner-sub", "Owner@example.com")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}
    assert client.get("/api/catalog", headers=owner_headers).status_code == 200
    assert client.get("/api/health", headers=owner_headers).json()["metadata"]
    assert client.get("/api/auth/session", headers=owner_headers).json() == {
        "user_id": "google-owner-sub",
        "username": "Owner@example.com",
    }
    assert client.post(
        "/api/ingest/scene",
        json={"source_path": "private-path"},
        headers=owner_headers,
    ).status_code == 404

    other_token = create_token("google-other-sub", "other@example.com")
    assert client.get(
        "/api/catalog",
        headers={"Authorization": f"Bearer {other_token}"},
    ).status_code == 403


def test_public_demo_allows_read_only_map_exploration(client, monkeypatch):
    import time
    import app.main as api
    import app.live_map as live_map

    monkeypatch.setattr(api, "PUBLIC_READ_ONLY", True)
    monkeypatch.setattr(live_map, "_cached", [{
        "key": "daily",
        "name": "Daily true color",
        "latest": "2026-11-29",
        "start": "2020-01-01",
        "max_zoom": 8,
        "template": "https://example.test/{time}/{z}/{y}/{x}.jpg",
    }])
    monkeypatch.setattr(live_map, "_checked", time.monotonic())

    assert client.get("/api/map/layers").status_code == 200
    places = client.get("/api/map/places?q=51.5%2C-0.1")
    assert places.status_code == 200
    assert places.json()[0]["name"] == "51.5,-0.1"
    assert client.post("/api/map/inspect", json={
        "question": "What can you see?",
        "lat": 51.5,
        "lon": -0.1,
        "zoom": 5,
        "layer": "daily",
        "time": "2026-11-29",
    }).status_code == 403


def test_workspace_api_accepts_configured_frontend_origin(monkeypatch):
    from starlette.requests import Request
    from app.workspace_api import same_origin

    monkeypatch.setenv("GEOSEARCH_ALLOWED_ORIGINS", "https://geosearch-demo.vercel.app")
    request = Request({
        "type": "http",
        "method": "POST",
        "path": "/api/assistant/chat",
        "headers": [
            (b"origin", b"https://geosearch-demo.vercel.app"),
            (b"host", b"geosearch-api.up.railway.app"),
        ],
    })
    same_origin(request)


def test_vite_origin_preflight_is_allowed(client):
    response = client.options(
        "/api/search/text/detailed",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


@pytest.mark.parametrize("payload", [
    {"query": " "}, {"query": "forest", "limit": 0},
    {"query": "forest", "date_start": "garbage"},
    {"query": "forest", "date_start": "2025-01-01", "date_end": "2024-01-01"},
    {"query": "forest", "bbox": [1, 2, 3]}, {"query": "forest", "bbox": [180, 0, -180, 1]},
])
def test_search_validation(client, payload):
    assert client.post("/api/search/text", json=payload).status_code == 422


def test_api_validation_and_private_data(client):
    assert client.get("/api/catalog?offset=-1").status_code == 422
    assert client.get("/api/catalog?sort=arbitrary").status_code == 422
    assert client.post("/api/change/analyze", json={"start_date": "2025-01-01", "end_date": "2024-01-01"}).status_code == 422
    assert client.post("/api/change/analyze", json={"start_date": "x", "end_date": "2024-01-01"}).status_code == 422
    assert client.post("/api/search/similar", json={"scene_id": "missing"}).status_code == 404
    assert client.get("/data/index/metadata.db").status_code == 404
    assert client.get("/api/media/%2e%2e/index/metadata.db").status_code == 404
    assert client.post("/api/ingest/upload", files={"file": ("data.exe", b"123")}).status_code == 422
    assert client.post("/api/ingest/upload", files={"file": ("empty.png", b"")}).status_code == 422


def test_accounts_and_review_export(client, settings, services):
    account = client.post("/api/auth/register", json={"username": "reviewer", "password": "test-password"})
    assert account.status_code == 200
    assert client.post("/api/auth/login", json={"username": "reviewer", "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "reviewer", "password": "test-password"}).status_code == 200
    for name, changed in [("area_2024-01-01.png", False), ("area_2024-03-01.png", True)]:
        services.ingest.ingest_scene(write_scene(settings.raw_dir / name, changed), trigger_change=False)
    analysis = client.post("/api/change/analyze", json={"start_date": "2024-01-01", "end_date": "2024-12-31"})
    assert analysis.status_code == 200 and analysis.json()
    queue = client.get("/api/review-queue").json()
    event = queue[0]
    assert event["changed_area_pct"] > 0
    assert client.get(event["before_preview"]).status_code == 200
    assert client.get(event["mask_preview"]).status_code == 200
    assert client.post(f'/api/review/{event["id"]}/decision', json={"analyst_label": "confirm"},
                       headers={"Authorization": "Bearer invalid"}).status_code == 401
    decision = client.post(f'/api/review/{event["id"]}/decision', json={"analyst_label": "confirm", "analyst_id": "spoofed"},
                           headers={"Authorization": f'Bearer {account.json()["token"]}'})
    assert decision.status_code == 200
    assert decision.json()["analyst_id"] == "reviewer"
    assert client.get("/api/review-queue").json() == []
    client.post("/api/change/analyze", json={"start_date": "2024-01-01", "end_date": "2024-12-31"})
    assert client.get("/api/review-queue").json() == []
    exported = client.get("/api/export/change-events/download")
    assert exported.status_code == 200 and exported.json()[0]["status"] == "confirmed"
    assert client.get("/api/export/change-events/download?format=csv").status_code == 200
    assert client.get(f'/api/audit/{event["id"]}').json()
    groups = client.get("/api/clusters").json()
    assert sum(group["count"] for group in groups["groups"]) == 2


def test_unrelated_locations_never_form_temporal_pairs(services, settings):
    before = write_scene(settings.raw_dir / "before_2024-01-01.png")
    after = write_scene(settings.raw_dir / "after_2024-03-01.png", True)
    sidecar = after.with_suffix(".geo.json")
    meta = json.loads(sidecar.read_text())
    meta["bounds"] = [30, 60, 30.0064, 60.0064]
    sidecar.write_text(json.dumps(meta))
    services.ingest.ingest_scene(before, trigger_change=False)
    assert services.ingest.ingest_scene(after)["change_events"] == []
    assert services.change.analyze("2024-01-01", "2024-12-31") == []


def test_plain_image_does_not_invent_date_or_coordinates(tmp_path):
    path = tmp_path / "unknown.png"
    path.write_bytes(png_bytes())
    scene = read_scene(path)
    assert scene.acquisition_date == "" and scene.bounds == () and scene.crs == ""


def test_interrupted_ingestion_is_repaired(services, settings, monkeypatch):
    source = write_scene(settings.raw_dir / "retry_2024-01-01.png")
    real_upsert = services.vectors.upsert_many
    monkeypatch.setattr(services.vectors, "upsert_many", lambda *a: (_ for _ in ()).throw(OSError("interrupted")))
    with pytest.raises(OSError):
        services.ingest.ingest_scene(source, trigger_change=False)
    monkeypatch.setattr(services.vectors, "upsert_many", real_upsert)
    result = services.ingest.ingest_scene(source, trigger_change=False)
    assert result["status"] == "indexed"
    assert len(services.metadata.list_scenes()) == 1
    assert services.search.search_image(source)[0]["scene_id"] == result["scene"]["id"]


def test_projected_geotiff_preserves_georeferencing(client, settings, services):
    import rasterio
    from rasterio.transform import from_origin
    path = settings.raw_dir / "forest_2024-02-01.tif"
    with rasterio.open(path, "w", driver="GTiff", width=64, height=64, count=3,
                       dtype="uint8", crs="EPSG:32632", transform=from_origin(500000, 5000000, 10, 10)) as raster:
        raster.write(np.random.default_rng(4).integers(10, 240, (3, 64, 64), dtype=np.uint8))
    result = services.ingest.ingest_scene(path, trigger_change=False)
    scene = read_scene(path)
    assert scene.crs == "EPSG:32632"
    assert scene.acquisition_date == "2024-02-01"
    record = client.get("/api/catalog").json()["items"][0]
    assert 8 < record["bounds"][0] < 10 and 44 < record["bounds"][1] < 46
    hits = client.post("/api/search/text", json={"query": "forest", "bbox": [8, 44, 10, 46]}).json()
    assert hits[0]["scene_id"] == result["scene"]["id"]
    assert services.search.search_image(path)[0]["scene_id"] == result["scene"]["id"]
