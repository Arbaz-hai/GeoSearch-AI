from __future__ import annotations

import logging
from functools import lru_cache
import os
import re
from typing import Any

from fastapi import FastAPI, HTTPException, Depends, Query, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, model_validator
from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import quote
import hashlib
import shutil
import tempfile
import threading

from app.auth import create_token, verify_token, optional_token
from app.services import ApplicationServices, create_services
from app.settings import allowed_web_origins, load_settings
from app.training_data.schema import feedback_from_event

logger = logging.getLogger(__name__)


class SearchFilters(BaseModel):
    limit: int = Field(default=20, ge=1, le=100)
    sensor: str | None = None
    date_start: str | None = None
    date_end: str | None = None
    bbox: list[float] | None = None

    @model_validator(mode="after")
    def validate_filters(self):
        for value in [self.date_start, self.date_end]:
            if value:
                date.fromisoformat(value)
        if self.date_start and self.date_end and self.date_start > self.date_end:
            raise ValueError("Start date must be before end date")
        if self.bbox is not None:
            import math
            if (len(self.bbox) != 4 or not all(math.isfinite(v) for v in self.bbox)
                    or not -180 <= self.bbox[0] < self.bbox[2] <= 180
                    or not -90 <= self.bbox[1] < self.bbox[3] <= 90):
                raise ValueError("Bounds must be west, south, east, north in WGS84")
        return self


class TextSearchRequest(SearchFilters):
    query: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def validate_query(self):
        self.query = self.query.strip()
        if not self.query:
            raise ValueError("Enter a search query")
        return self


class ImageSearchRequest(SearchFilters):
    image_path: str
    limit: int = Field(default=20, ge=1, le=100)
    sensor: str | None = None
    date_start: str | None = None
    date_end: str | None = None
    bbox: list[float] | None = None


class SimilarSceneRequest(BaseModel):
    scene_id: str
    limit: int = Field(default=20, ge=1, le=100)


class ChangeRequest(SearchFilters):
    start_date: str
    end_date: str
    bbox: list[float] | None = None

    @model_validator(mode="after")
    def validate_range(self):
        if date.fromisoformat(self.start_date) > date.fromisoformat(self.end_date):
            raise ValueError("Start date must be before end date")
        return self


class IngestRequest(BaseModel):
    source_path: str
    source_id: str | None = None


class DecisionRequest(BaseModel):
    analyst_label: str = Field(pattern=r"^(confirm|reject|relabel:.+)$", max_length=100)
    analyst_id: str | None = None
    note: str | None = None


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str
    password: str



def _filters(payload: Any) -> dict[str, Any]:
    return {
        key: value
        for key, value in {
            "sensor": payload.sensor,
            "date_start": payload.date_start,
            "date_end": payload.date_end,
            "bbox": payload.bbox,
        }.items()
        if value is not None
    }


settings = load_settings()

if settings.offline_mode:
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

services: ApplicationServices = create_services(settings)

from fastapi.staticfiles import StaticFiles

app = FastAPI(
    title="GeoSearch AI",
    description="AI-powered satellite imagery semantic search and change detection platform.",
    version="2.0.0",
    docs_url=None if os.getenv("GEOSEARCH_PUBLIC_READ_ONLY", "").lower() == "true" else "/api/docs",
    redoc_url=None if os.getenv("GEOSEARCH_PUBLIC_READ_ONLY", "").lower() == "true" else "/api/redoc",
    openapi_url=None if os.getenv("GEOSEARCH_PUBLIC_READ_ONLY", "").lower() == "true" else "/openapi.json",
)

ingest_lock = threading.RLock()
PUBLIC_READ_ONLY = os.getenv("GEOSEARCH_PUBLIC_READ_ONLY", "").lower() == "true"

def _public_demo_route_allowed(method: str, path: str) -> bool:
    if method in {"GET", "HEAD"}:
        return (
            path in {
                "/api/health",
                "/api/library",
                "/api/catalog",
                "/api/clusters",
                "/api/map/layers",
                "/api/map/places",
            }
            or path.startswith("/api/media/")
            or re.fullmatch(r"/api/scene/[^/]+(?:/download)?", path) is not None
        )
    return method == "POST" and path in {
        "/api/search/text",
        "/api/search/text/detailed",
        "/api/search/similar",
    }


def _private_owner_email() -> str:
    return os.getenv("GEOSEARCH_PRIVATE_OWNER_EMAIL", "").strip().casefold()


def _request_user(request: Request) -> dict[str, Any] | None:
    authorization = request.headers.get("authorization", "")
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.casefold() != "bearer" or not token:
        return None
    try:
        return verify_token(
            HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        )
    except HTTPException:
        return None


def _is_private_owner(user: dict[str, Any] | None, owner_email: str) -> bool:
    return bool(
        user
        and user.get("user_id", "").startswith("google-")
        and user.get("username", "").strip().casefold() == owner_email
    )


@app.middleware("http")
async def enforce_public_demo_read_only(request, call_next):
    if request.method != "OPTIONS":
        owner_email = _private_owner_email()
        if owner_email:
            path = request.url.path
            if (
                request.method == "POST" and path == "/api/auth/google"
                or request.method == "GET" and path == "/api/auth/config"
                or request.method == "GET" and path == "/api/health"
            ):
                return await call_next(request)

            user = _request_user(request)
            if user is None:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Sign in with the authorized Google account."},
                )
            if not _is_private_owner(user, owner_email):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "This private workspace is restricted to its owner."},
                )
            return await call_next(request)

    if (
        PUBLIC_READ_ONLY
        and request.method != "OPTIONS"
        and not _public_demo_route_allowed(request.method, request.url.path)
    ):
        return JSONResponse(
            status_code=403,
            content={"detail": "This public demo is read-only."},
        )
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(allowed_web_origins()),
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Content-Disposition"],
)


def _to_web_path(local_path: str | None) -> str | None:
    if not local_path:
        return None
    return _preview_url(local_path, settings.tile_dir)


@lru_cache(maxsize=4096)
def _preview_url(local_path, tile_dir):
    try:
        relative = Path(local_path).resolve().relative_to(tile_dir.resolve())
        return "/api/media/" + quote(relative.as_posix())
    except ValueError:
        return None


def _previews(records: list[dict]) -> list[dict]:
    for record in records:
        for key in ("preview_path", "tile_preview_path", "before_preview", "after_preview", "mask_preview", "mask_preview_path"):
            if record.get(key):
                record[key] = _to_web_path(record[key])
    return records


@app.get("/api/media/{relative:path}")
def media(relative: str):
    target = (settings.tile_dir / relative).resolve()
    if (not target.is_relative_to(settings.tile_dir.resolve()) or not target.is_file()
            or target.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}):
        raise HTTPException(404, "Preview not found")
    return FileResponse(target)



@app.post("/api/auth/register")
def auth_register(request: RegisterRequest) -> dict[str, Any]:
    try:
        account = services.metadata.create_user(request.username, request.password)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    token = create_token(account["id"], account["username"])
    return {"token": token, "username": account["username"], "user_id": account["id"]}


@app.post("/api/auth/login")
def auth_login(request: LoginRequest) -> dict[str, Any]:
    account = services.metadata.authenticate_user(request.username, request.password)
    if not account:
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    token = create_token(account["id"], account["username"])
    return {"token": token, "username": account["username"], "user_id": account["id"]}



@app.get("/api/health")
def health(request: Request) -> dict[str, Any]:
    owner_email = _private_owner_email()
    if owner_email and not _is_private_owner(_request_user(request), owner_email):
        return {"status": "ok"}
    model_status = _model_status()
    return {
        "status": "ok",
        "application": "GeoSearch AI",
        "offline_mode": settings.offline_mode,
        "metadata": services.metadata.statistics(),
        "vectors": services.vectors.stats(),
        "models": model_status,
        "capabilities": {
            "text_search": "hybrid" if services.ingest.regions.staged or "fallback" not in services.text_encoder.backend else "metadata",
            "image_search": services.text_encoder.backend,
            "change_detection": services.change.model.backend,
            "temporal_scenes": sum(bool(s["acquisition_date"] and s["crs"] and len(s["bounds"]) == 4
                                       and s["metadata"].get("temporal_eligible") is not False)
                                   for s in services.metadata.list_scenes()),
        },
    }


def _model_status() -> dict[str, Any]:
    names = ["clip", "blip", "qwen3", "remoteclip", "prithvi"]
    result = {}
    for name in names:
        path = settings.model_path(name)
        staged = path.exists() and path.is_dir() and any(path.iterdir())
        result[name] = {"staged": staged, "path": str(path)}
    return result



@app.post("/api/search/text")
def search_text(request: TextSearchRequest) -> list[dict[str, Any]]:
    f = _filters(request)
    res = services.search.search_text(request.query, request.limit, f)
    for r in res:
        if r.get("preview_path"):
            r["preview_path"] = _to_web_path(r["preview_path"])
        if r.get("tile_preview_path"):
            r["tile_preview_path"] = _to_web_path(r["tile_preview_path"])
    return res


@app.post("/api/search/text/detailed")
def search_text_detailed(request: TextSearchRequest) -> dict[str, Any]:
    f = _filters(request)
    outcome = services.search.search_text_with_status(request.query, request.limit, f)
    for r in outcome.get("results", []):
        if r.get("preview_path"):
            r["preview_path"] = _to_web_path(r["preview_path"])
        if r.get("tile_preview_path"):
            r["tile_preview_path"] = _to_web_path(r["tile_preview_path"])
    return outcome


@app.post("/api/search/image")
def search_image(request: ImageSearchRequest) -> list[dict[str, Any]]:
    try:
        return _previews(services.search.search_image(request.image_path, request.limit, _filters(request)))
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@app.post("/api/search/similar")
def search_similar(request: SimilarSceneRequest) -> list[dict[str, Any]]:
    if not services.metadata.get_scene(request.scene_id):
        raise HTTPException(404, "Scene not found")
    return _previews(services.search.find_similar_to_scene(request.scene_id, request.limit))



@app.get("/api/library")
def library(limit: int = 500) -> list[dict[str, Any]]:
    """Return scene-level metadata and thumbnails."""
    scenes = services.metadata.list_scenes()[:max(1, min(limit, 5000))]
    result = []
    for scene in scenes:
        tiles = services.metadata.list_tiles(scene["id"])
        preview = scene["metadata"].get("preview_path") or (tiles[0]["preview_path"] if tiles else None)
        result.append({
            "scene_id": scene["id"],
            "source_id": scene["source_id"],
            "sensor": scene["sensor"],
            "acquisition_date": scene["acquisition_date"],
            "crs": scene["crs"],
            "bounds": scene["bounds"],
            "preview_path": _to_web_path(preview),
            "tile_count": len(tiles),
            "description": scene["metadata"].get("description", ""),
            "caption": scene["metadata"].get("caption", ""),
            "cloud_cover": scene["metadata"].get("cloud_cover", None),
            "resolution": scene["metadata"].get("resolution", None),
        })
    return result


@app.get("/api/scene/{scene_id}")
def get_scene(scene_id: str) -> dict[str, Any]:
    scene = services.metadata.get_scene(scene_id)
    if scene is None:
        raise HTTPException(status_code=404, detail="Scene not found")
    tiles = services.metadata.list_tiles(scene_id)
    return {**scene, "tile_count": len(tiles), "tiles": _previews(tiles[:10])}



@app.post("/api/change/analyze")
def analyze_change(request: ChangeRequest) -> list[dict[str, Any]]:
    return services.change.analyze(request.start_date, request.end_date, request.bbox)


@app.get("/api/review-queue")
def review_queue() -> list[dict[str, Any]]:
    queue = services.change.review_queue()
    for item in queue:
        if item.get("before_preview"):
            item["before_preview"] = _to_web_path(item["before_preview"])
        if item.get("after_preview"):
            item["after_preview"] = _to_web_path(item["after_preview"])
        if item.get("mask_preview"):
            item["mask_preview"] = _to_web_path(item["mask_preview"])
    return queue


@app.post("/api/review/{event_id}/decision")
def review_decision(
    event_id: str,
    request: DecisionRequest,
    _user: dict[str, Any] | None = Depends(optional_token),
) -> dict[str, Any]:
    event = services.metadata.get_change_event(event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Change event not found")
    try:
        analyst_id = _user["username"] if _user else request.analyst_id
        decision = services.metadata.record_decision(
            event_id, request.analyst_label, analyst_id, request.note
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    after_tile = services.metadata.get_tile(event["after_tile_id"])
    services.feedback.append(
        feedback_from_event(
            {**event, "location": after_tile["bounds"] if after_tile else []},
            request.analyst_label,
            analyst_id,
        )
    )
    return decision


@app.get("/api/audit/{entity_id}")
def audit_log(entity_id: str) -> list[dict[str, Any]]:
    return services.metadata.audit_log(entity_id)


@app.get("/api/audit")
def audit_log_all(limit: int = 100) -> list[dict[str, Any]]:
    return services.metadata.audit_log()[-limit:]



@app.post("/ingest/scene")
@app.post("/api/ingest/scene")
def ingest_scene(request: IngestRequest) -> dict[str, Any]:
    try:
        with ingest_lock:
            return services.ingest.ingest_path(request.source_path, request.source_id)
    except (FileNotFoundError, ValueError) as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except Exception as error:
        logger.exception("Ingestion error for %s", request.source_path)
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {error}") from error



@app.get("/api/admin/stats")
def admin_stats() -> dict[str, Any]:
    return {
        **services.metadata.statistics(),
        **services.vectors.stats(),
        "models": _model_status(),
    }


@app.get("/api/vectors/{collection}")
def vector_records(collection: str, limit: int = 500) -> list[dict[str, Any]]:
    if collection not in {settings.semantic_collection, settings.visual_collection}:
        raise HTTPException(status_code=404, detail="Unknown vector collection")
    return services.vectors.all_points(collection)[: max(1, min(limit, 5000))]


@app.post("/api/export/change-events")
def export_change_events() -> dict[str, str]:
    return services.export.export_change_events()



def _catalog_record(scene: dict, tile_count: int = 1) -> dict:
    from app.ingestion.tiler import to_wgs84_bounds
    meta = scene["metadata"]
    return {
        "scene_id": scene["id"], "source_id": scene["source_id"],
        "title": meta.get("title", scene["source_id"]), "sensor": scene["sensor"],
        "category": meta.get("category", "Unclassified"), "dataset": meta.get("dataset", "My imports"),
        "acquisition_date": scene["acquisition_date"] or None,
        "bounds": list(to_wgs84_bounds(scene["bounds"], scene["crs"])) if scene["bounds"] else [], "crs": scene["crs"],
        "preview_path": _to_web_path(meta.get("preview_path")),
        "description": meta.get("description", ""), "resolution": meta.get("resolution"),
        "cloud_cover": meta.get("cloud_cover"), "tile_count": tile_count,
        "source_url": meta.get("source_url"), "license": meta.get("license"),
        "label_source": meta.get("label_source"), "bands": meta.get("bands"),
        "created_at": scene["created_at"],
    }


@app.get("/api/catalog")
def catalog(q: str = "", category: str = "", dataset: str = "", sort: Literal["name", "newest", "oldest"] = "name",
            offset: int = Query(0, ge=0), limit: int = Query(48, ge=1, le=100)):
    page = services.metadata.catalog_page(q, category, dataset, sort, limit, offset)
    page["items"] = [_catalog_record(s) for s in page["items"]]
    return page


@app.get("/api/scene/{scene_id}/download")
def download_scene(scene_id: str):
    scene = services.metadata.get_scene(scene_id)
    if not scene or not Path(scene["source_path"]).is_file():
        raise HTTPException(404, "Source image not found")
    return FileResponse(scene["source_path"], filename=Path(scene["source_path"]).name)


def _save_upload(file: UploadFile, limit: int = 100 * 1024**2) -> Path:
    from app.pipelines.ingest_pipeline import SUPPORTED_IMAGE_EXTENSIONS
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in SUPPORTED_IMAGE_EXTENSIONS | {".zip"}:
        raise HTTPException(422, "Choose a GeoTIFF, PNG, JPEG, WebP, JP2 or ZIP file")
    folder = settings.raw_dir / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=folder, suffix=".part", delete=False) as output:
            temporary = Path(output.name)
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, "File exceeds the upload limit. Import larger files by local path.")
                digest.update(chunk)
                output.write(chunk)
        if not size:
            raise HTTPException(422, "The file is empty")
        # Preserve the source name for searchable descriptions, but never paths.
        safe_name = Path((file.filename or "image").replace("\\", "/")).name
        target = folder / digest.hexdigest()[:16] / safe_name
        target.parent.mkdir(exist_ok=True)
        temporary.replace(target)
        return target
    finally:
        if temporary and temporary.exists():
            temporary.unlink()
        file.file.close()


@app.post("/api/ingest/upload")
def upload_scene(file: UploadFile = File(...)):
    with ingest_lock:
        path = _save_upload(file)
        return services.ingest.ingest_path(path)


@app.post("/api/search/upload")
def search_upload(file: UploadFile = File(...)):
    if Path(file.filename or "").suffix.lower() == ".zip":
        raise HTTPException(422, "Image search requires a single image")
    path = _save_upload(file)
    try:
        return _previews(services.search.search_image(path, 24))
    except (OSError, ValueError) as error:
        raise HTTPException(422, "Unable to read this image") from error


@app.get("/api/clusters")
def clusters(count: int = Query(6, ge=2, le=12)):
    regions = services.ingest.regions
    groups = regions.groups(count) if regions.staged else {}
    result = ({"clusters":groups, "cluster_count":len(groups), "method":"CLIP k-means"} if groups
              else services.cluster.cluster_overview(max_clusters=count))
    scenes = {scene["id"]: scene for scene in services.metadata.list_scenes()}
    result["groups"] = [{"id": int(key), "count": len(ids),
                         "samples": [_catalog_record(scenes[id]) for id in ids[:4] if id in scenes]}
                        for key, ids in sorted(result["clusters"].items())]
    return result


@app.get("/api/cluster")
def cluster_neighbors(tile_id: str):
    if not services.metadata.get_tile(tile_id):
        raise HTTPException(404, "Tile not found")
    return {"neighbors": _previews(services.search.find_similar_tile(tile_id))}


@app.get("/api/export/change-events/download")
def download_events(format: Literal["json", "csv"] = "json"):
    paths = services.export.export_change_events()
    return FileResponse(paths[format], filename=f"geosearch-changes.{format}")


# Gradio is an optional legacy interface, never an API startup dependency.
from app.workspace_api import router as workspace_router
app.include_router(workspace_router)
from app.live_map import router as map_router
app.include_router(map_router)

if os.getenv("GEOSEARCH_ENABLE_GRADIO") == "1":
    import gradio as gr
    from app.ui.gradio_app import create_gradio_app, get_ui_options
    ui_theme, ui_css, ui_js = get_ui_options()
    demo = create_gradio_app(services, theme=ui_theme, css=ui_css, js=ui_js)
    app = gr.mount_gradio_app(app, demo, path="/gradio")

frontend = settings.root_dir / "frontend" / "dist"
if (frontend / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=str(frontend / "assets")), name="frontend-assets")

    @app.get("/", include_in_schema=False)
    def homepage():
        return FileResponse(frontend / "index.html")

