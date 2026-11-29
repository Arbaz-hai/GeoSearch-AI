import mimetypes
import os
import re
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field, SecretStr
from fastapi.responses import Response
from PIL import Image

from app import google_workspace as google
from app.auth import verify_token
from app.conversation.assistant import answer, visible_observation
from app.conversation.speech import synthesize_reply, transcribe
from app.pipelines.import_jobs import ImportJobs
from app.pipelines.pair_compare import compare_pair, read_photo
from app.pipelines.area_coverage import engine, image_report, scene_report
from app.settings import allowed_web_origins


def same_origin(request: Request):
    origin = request.headers.get("origin")
    if (
        request.method != "GET"
        and origin
        and urlparse(origin).netloc != request.headers.get("host")
        and origin not in allowed_web_origins()
    ):
        raise HTTPException(
            403, "Open GeoSearch in its configured workspace to perform this action."
        )


router = APIRouter(prefix="/api", dependencies=[Depends(same_origin)])
_job_manager = None
_lock = Lock()


def jobs():
    global _job_manager
    from app import main

    with _lock:
        if _job_manager is None or _job_manager.services is not main.services:
            _job_manager = ImportJobs(main.services, main.ingest_lock)
        return _job_manager


class ChatRequest(BaseModel):
    coverage_view: Literal["aerial", "street"] = "aerial"
    language: Literal["auto","hi-IN","en-IN"] = "auto"
    question: str = Field(min_length=1, max_length=1200)
    scene_id: str | None = Field(None, max_length=180)
    previous_subject: str = Field("", max_length=200)
    previous_matches: list[Annotated[str, Field(max_length=180)]] = Field(default_factory=list, max_length=5)


class LocalPath(BaseModel):
    path: str = Field(min_length=1, max_length=2048)


class SpokenReply(BaseModel):
    language: Literal["auto","hi-IN","en-IN"] = "auto"
    text: str = Field(min_length=1, max_length=1600)
    local_only: bool = False


@router.post("/assistant/speak")
def speak_reply(body: SpokenReply):
    if not body.text.strip():
        raise HTTPException(422, "There is no reply to read.")
    try:
        wav, provider, language = synthesize_reply(body.text, body.local_only, body.language)
        return Response(wav, media_type="audio/wav", headers={
            "Cache-Control": "no-store", "X-Voice-Provider": provider, "Content-Language": language,
        })
    except Exception as exc:
        raise HTTPException(503, "No voice is available for this reply. You can still read it on screen.") from exc


class Credential(BaseModel):
    credential: SecretStr


class DriveRequest(BaseModel):
    access_token: SecretStr
    file_id: str = Field("", max_length=160)
    scene_id: str | None = Field(None, max_length=180)


@router.get("/integrations")
def integrations():
    from app import main
    from app.conversation.speech import sarvam_key

    try:
        response = httpx.get(
            "http://127.0.0.1:11434/api/tags", timeout=1.5, trust_env=False
        )
        response.raise_for_status()
        models = {m["name"] for m in response.json().get("models", [])}
    except (ValueError, KeyError, httpx.HTTPError):
        models = set()
    text_model = os.getenv("GEOSEARCH_QWEN_MODEL", "qwen3:0.6b")
    vision_model = os.getenv("GEOSEARCH_VISION_MODEL", "qwen3-vl:2b-instruct")
    return {
        "google_client_id": os.getenv("GOOGLE_CLIENT_ID", ""),
        "text_model": text_model if text_model in models else None,
        "vision_model": vision_model if vision_model in models else None,
        "picker_key": os.getenv("GOOGLE_PICKER_API_KEY", ""),
        "google_project_number": os.getenv("GOOGLE_PROJECT_NUMBER", ""),
        "sarvam": bool(sarvam_key()),
        "whisper": (main.settings.model_dir / "whisper-tiny/model.bin").is_file(),
        "clip": main.services.ingest.regions.staged,
    }


@router.get("/auth/config")
def auth_config():
    return {"google_client_id": os.getenv("GOOGLE_CLIENT_ID", "")}


@router.get("/auth/session")
def auth_session(user=Depends(verify_token)):
    return {"user_id": user["user_id"], "username": user["username"]}


@router.post("/assistant/chat")
def chat(body: ChatRequest):
    from app import main

    if not body.question.strip():
        raise HTTPException(422, "Enter a question.")
    try:
        return answer(
            main.services,
            body.question,
            body.scene_id,
            body.previous_subject,
            main._catalog_record,
            body.previous_matches,
            body.language,
            body.coverage_view,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/assistant/transcribe")
def speech(file: UploadFile = File(...), local_only: bool = Form(False)):
    from app import main

    data = file.file.read(4 * 1024**2 + 1)
    if len(data) > 4 * 1024**2:
        raise HTTPException(413, "Record up to 30 seconds of audio.")
    try:
        return transcribe(
            data,
            Path(file.filename or "recording.webm").name,
            file.content_type,
            main.settings.model_dir / "whisper-tiny",
            local_only,
        )
    except (ValueError, OSError, RuntimeError) as exc:
        raise HTTPException(
            422, "Unable to transcribe this recording. Try again or type your question."
        ) from exc


@router.post("/change/pair")
def pair(
    before: UploadFile = File(...),
    after: UploadFile = File(...),
    threshold: int = Form(24, ge=1, le=128),
    view: Literal["aerial", "street"] = Form("aerial"),
):
    from app import main
    if any(f.size and f.size > 100 * 1024**2 for f in (before, after)):
        raise HTTPException(413, "Choose comparison images under 100 MB each.")
    try:
        return compare_pair(before.file, after.file, threshold, segmenter=engine(main.settings.model_dir), view=view)
    except (ValueError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/scene/{scene_id}/coverage")
def scene_coverage(scene_id: str, view: Literal["aerial", "street"] = "aerial"):
    from app import main

    scene = main.services.metadata.get_scene(scene_id)
    if not scene:
        raise HTTPException(404, "Image not found.")
    try:
        return scene_report(main.services, scene, view)
    except (ValueError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "Unable to read this image.") from exc


def example_paths(settings, pair_id):
    # Fixed official sample IDs. Client input never supplies a filesystem path.
    if not 638 <= pair_id <= 645:
        raise HTTPException(404, "Example pair not found.")
    folder = settings.raw_dir / "levir-plus"
    return (folder / f"LEVIR-{pair_id}-before.png", folder / f"LEVIR-{pair_id}-after.png",
            settings.data_dir / "references" / "levir-plus" / f"{pair_id}.png")


@router.get("/change/examples")
def examples():
    from app import main
    return [{"id": i, "name": f"Site {i}"} for i in range(638, 646)
            if all(path.is_file() for path in example_paths(main.settings, i))]


@router.post("/change/examples/{pair_id}")
def example_comparison(pair_id: int, threshold: int = Form(24, ge=1, le=128)):
    from app import main

    first, last, reference = example_paths(main.settings, pair_id)
    if not all(path.is_file() for path in (first, last, reference)):
        raise HTTPException(404, "This example is unavailable.")
    folder = main.settings.model_dir
    files = (first, last, reference, folder / "area/yolo.onnx", folder / "area/aerial.onnx")
    version = tuple(path.stat().st_mtime_ns if path.is_file() else 0 for path in files)
    return _example_result(first, last, reference, threshold, folder, version)


@lru_cache(maxsize=12)
def _example_result(first, last, reference, threshold, model_dir, version):
    import numpy as np
    with first.open("rb") as a, last.open("rb") as b, Image.open(reference) as labels:
        result = compare_pair(a, b, threshold, segmenter=engine(model_dir))
        result["reference_building_change_pct"] = round(float((np.asarray(labels.convert("L")) > 127).mean() * 100), 2)
    return result


@router.post("/change/examples/{pair_id}/describe")
def describe_example(pair_id: int, question: str = Form(min_length=1, max_length=600)):
    from app import main
    first, last, _ = example_paths(main.settings, pair_id)
    if not first.is_file() or not last.is_file():
        raise HTTPException(404, "This example is unavailable.")
    with first.open("rb") as a, last.open("rb") as b:
        return _describe_pair(a, b, question, "aerial", main.settings.model_dir)


@router.get("/imports")
def import_status():
    return jobs().recent()


@router.post("/change/pair/describe")
def describe_pair(before: UploadFile = File(...), after: UploadFile = File(...),
                  view: Literal["aerial", "street"] = Form("aerial"),
                  question: str = Form("Describe the visible scene briefly.", min_length=1, max_length=600)):
    from app import main
    if any(f.size and f.size > 100 * 1024**2 for f in (before, after)):
        raise HTTPException(413, "Choose comparison images under 100 MB each.")
    try:
        return _describe_pair(before.file, after.file, question, view, main.settings.model_dir)
    except (ValueError, OSError, httpx.HTTPError, Image.DecompressionBombError) as exc:
        raise HTTPException(
            422,
            "Unable to describe this pair. Check the local vision model and image files.",
        ) from exc


def _describe_pair(before, after, question, view, model_dir):
    size = 1024 if view == "aerial" else 512
    measured = re.search(r"percent|%|coverage|area breakdown|how much|proportion|fraction|प्रतिशत|कितन|हिस्सा", question, re.I)
    replies = {}
    for period, file in (("before", before), ("after", after)):
        image = read_photo(file, size if measured else 512)
        if measured:
            mask, reason = engine(model_dir).mask(image, view)
            if mask is None:
                replies[period] = reason
            else:
                report = image_report(mask, view)
                shares = ", ".join(f"{row['label']} {row['pct']:g}%" for row in report["rows"])
                replies[period] = f"Estimated visible area shares are {shares}. {report['method']}"
        else:
            replies[period] = visible_observation(image, question)
    return replies


@router.post("/imports/path", status_code=202)
def import_path(body: LocalPath):
    try:
        return jobs().create(body.path)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/imports/upload", status_code=202)
def import_upload(file: UploadFile = File(...)):
    from app.main import _save_upload

    return jobs().create(_save_upload(file, 32 * 1024**3))


@router.post("/imports/{job}/retry", status_code=202)
def retry(job: str):
    try:
        return jobs().retry(job)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/auth/google")
def google_login(body: Credential):
    return google.sign_in(body.credential.get_secret_value())


@router.post("/google/{operation}")
def drive(operation: str, body: DriveRequest, user=Depends(verify_token)):
    from app import main

    try:
        with httpx.Client(
            headers={"Authorization": "Bearer " + body.access_token.get_secret_value()},
            timeout=120,
        ) as client:
            google.authorize(client, user)
            if operation == "import":
                path = google.drive_import(
                    client, body.file_id, main.settings.raw_dir / "google-drive"
                )
                return jobs().create(path)
            if operation == "export" and body.scene_id:
                scene = main.services.metadata.get_scene(body.scene_id)
                if not scene or not Path(scene["source_path"]).is_file():
                    raise HTTPException(404, "Image no longer available.")
                path = Path(scene["source_path"])
                mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                with path.open("rb") as src:
                    return google.export_file(client, path.name, mime, mime, src)
            if operation == "export":
                return google.export_catalog(
                    client, main.services.metadata.list_scenes()
                )
            raise HTTPException(404, "Unknown Drive operation.")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            502, "Could not connect to Google. Check your connection and try again."
        ) from exc
