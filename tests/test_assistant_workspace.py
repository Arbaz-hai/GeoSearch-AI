import io
import time
import zipfile
from pathlib import Path

import httpx
import numpy as np
import pytest
from PIL import Image
from fastapi.testclient import TestClient

from app.conversation import assistant
from app.index.regions import patches
from app.google_workspace import drive_import, export_catalog


def image(split=50, size=(100, 100)):
    rgb = np.full((size[1], size[0], 3), 90, np.uint8)
    rgb[:, :split] = [12, 180, 30]
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def client(services, settings, monkeypatch):
    from app import main

    monkeypatch.setattr(main, "services", services)
    monkeypatch.setattr(main, "settings", settings)
    return TestClient(main.app)


def test_changed_area_and_vegetation_units(client):
    inputs = {"before": ("t0.png", image()), "after": ("t1.png", image(80))}
    result = client.post("/api/change/pair", files=inputs).json()
    assert [
        result[k]
        for k in (
            "changed_pct",
            "similar_pct",
            "green_before",
            "green_after",
            "green_delta",
        )
    ] == [30, 70, 50, 80, 30]
    assert result["overlay"].startswith("data:image/png;base64,")
    same = client.post(
        "/api/change/pair", files={**inputs, "after": inputs["before"]}
    ).json()
    assert same["changed_pct"] == 0
    assert (
        client.post(
            "/api/change/pair",
            files={**inputs, "after": ("wrong.png", image(size=(80, 30)))},
        ).status_code
        == 422
    )


def test_background_zip_preserves_original_and_can_repeat(client, tmp_path, services):
    archive = tmp_path / "images.zip"
    with zipfile.ZipFile(archive, "w") as out:
        out.writestr("large.png", image(size=(1600, 800)))
        out.writestr("bad.png", b"bad file")

    def wait(job):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            item = next(j for j in client.get("/api/imports").json() if j["id"] == job)
            if item["state"] == "partial":
                return item
            time.sleep(0.05)
        pytest.fail("Import did not finish")

    job = client.post("/api/imports/path", json={"path": str(archive)}).json()["id"]
    status = wait(job)
    assert (status["added"], status["failed"], status["done"]) == (1, 1, 2)
    scene = services.metadata.list_scenes()[0]
    with (
        Image.open(scene["source_path"]) as original,
        Image.open(scene["metadata"]["preview_path"]) as reduced,
    ):
        assert original.size == (1600, 800) and reduced.size == (512, 256)
    retry = client.post(f"/api/imports/{job}/retry").json()["id"]
    assert wait(retry)["duplicates"] == 1


def test_google_session_and_cross_origin(client, monkeypatch):
    from app import google_workspace as g

    monkeypatch.delenv("GEOSEARCH_PRIVATE_OWNER_EMAIL", raising=False)
    assert (
        client.post("/api/google/export", json={"access_token": "fake"}).status_code
        == 401
    )
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test.apps.googleusercontent.com")

    def verify(token, request, aud):
        assert token == "fixture" and aud.startswith("test.")
        return {
            "sub": "unique123",
            "email": "alice@example.com",
            "email_verified": True,
        }

    monkeypatch.setattr(g.id_token, "verify_oauth2_token", verify)
    reply = client.post("/api/auth/google", json={"credential": "fixture"}).json()
    assert reply["user_id"] == "google-unique123" and reply["token"].startswith(
        "google-unique123:"
    )
    assert (
        client.post(
            "/api/imports/path",
            headers={"Origin": "https://external.example"},
            json={"path": "."},
        ).status_code
        == 403
    )


def test_google_sign_in_is_limited_to_private_workspace_owner(client, monkeypatch):
    from app import google_workspace as g

    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test.apps.googleusercontent.com")
    monkeypatch.setenv("GEOSEARCH_PRIVATE_OWNER_EMAIL", "owner@example.com")
    monkeypatch.setattr(
        g.id_token,
        "verify_oauth2_token",
        lambda *_: {
            "sub": "owner123",
            "email": "Owner@example.com",
            "email_verified": True,
        },
    )

    response = client.post("/api/auth/google", json={"credential": "fixture"})
    assert response.status_code == 200
    assert response.json()["username"] == "Owner@example.com"

    monkeypatch.setattr(
        g.id_token,
        "verify_oauth2_token",
        lambda *_: {
            "sub": "other123",
            "email": "other@example.com",
            "email_verified": True,
        },
    )
    response = client.post("/api/auth/google", json={"credential": "fixture"})
    assert response.status_code == 403


def test_drive_sheet_import_and_export(tmp_path):
    calls = []

    def respond(r):
        calls.append((r.method, r.url.path))
        if r.url.path.endswith("/sheet1234"):
            return httpx.Response(
                200,
                json={
                    "name": "sample",
                    "mimeType": "application/vnd.google-apps.spreadsheet",
                },
            )
        if r.url.path.endswith("/export"):
            return httpx.Response(200, text="drive_file_id\nphoto1234\n")
        if r.url.params.get("alt") == "media":
            return httpx.Response(200, content=image())
        if r.method == "POST":
            return httpx.Response(
                200, headers={"Location": "https://www.googleapis.com/upload/session"}
            )
        if r.method == "PUT":
            return httpx.Response(200, json={"id": "sheetexport"})
        return httpx.Response(200, json={"name": "sample.png", "mimeType": "image/png"})

    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        folder = drive_import(http, "sheet1234", tmp_path)
        assert next(folder.glob("*.png")).read_bytes() == image()
        assert drive_import(http, "sheet1234", tmp_path) == folder
        assert "sheetexport" in export_catalog(http, [])["url"]
    assert ("PUT", "/upload/session") in calls


def test_guardrails_and_fallback(client, monkeypatch):
    def offline(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(assistant, "ollama", offline)
    assert assistant.interpret("show me homes", "") == "residential houses"
    response = client.post(
        "/api/assistant/chat", json={"question": "What is the capital of France?"}
    ).json()
    assert response["matches"] == []
    assert (
        client.post(
            "/api/assistant/chat",
            json={"question": "describe it", "scene_id": "absent"},
        ).status_code
        == 422
    )
    assert len(list(patches(Image.new("RGB", (512, 256))))) == 5
    assert len(list(patches(Image.new("RGB", (64, 64))))) == 1
