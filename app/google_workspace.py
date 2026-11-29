"""Google identity and user-selected Drive files. OAuth access tokens last one request."""

import csv
import hashlib
import io
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from fastapi import HTTPException
from google.auth.transport.requests import Request
from google.auth.exceptions import GoogleAuthError
from google.oauth2 import id_token

from app.auth import create_token
from app.pipelines.ingest_pipeline import SUPPORTED_IMAGE_EXTENSIONS

DRIVE = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
SHEET = "application/vnd.google-apps.spreadsheet"
DRAWING = "application/vnd.google-apps.drawing"
FILE_ID = re.compile(r"[A-Za-z0-9_-]{8,160}")


def sign_in(credential):
    audience = os.getenv("GOOGLE_CLIENT_ID")
    if not audience:
        raise HTTPException(503, "Set GOOGLE_CLIENT_ID to enable Google sign-in.")
    try:
        claims = id_token.verify_oauth2_token(credential, Request(), audience)
        email = str(claims.get("email") or "").strip()
        if (
            not claims.get("email_verified")
            or not email
            or not claims.get("sub")
        ):
            raise ValueError("Unverified account")
    except (ValueError, GoogleAuthError):
        raise HTTPException(401, "Google could not verify this sign-in.") from None
    owner_email = os.getenv("GEOSEARCH_PRIVATE_OWNER_EMAIL", "").strip().casefold()
    if owner_email and email.casefold() != owner_email:
        raise HTTPException(403, "This private workspace is restricted to its owner.")
    uid, name = "google-" + claims["sub"], email
    return {"token": create_token(uid, name), "username": name, "user_id": uid}


def check(response):
    if response.is_error:
        raise HTTPException(
            403 if response.status_code in (401, 403, 404) else 502,
            "Google could not complete the request. Reconnect and select an accessible file.",
        )
    return response


def authorize(client, user):
    if not user["user_id"].startswith("google-"):
        raise HTTPException(403, "Sign in to GeoSearch with Google first.")
    profile = check(client.get("https://www.googleapis.com/oauth2/v3/userinfo")).json()
    if "google-" + str(profile.get("sub")) != user["user_id"]:
        raise HTTPException(403, "Choose the same Google account you used to sign in.")


def download_file(client, file_id, folder, allow_manifest=True):
    if not FILE_ID.fullmatch(file_id):
        raise ValueError("Invalid Drive file ID.")
    url = f"{DRIVE}/{file_id}"
    info = check(client.get(url, params={"fields": "name,mimeType,size"})).json()
    mime = info["mimeType"]
    name = Path(info["name"].replace("\\", "/")).name
    suffix = Path(name).suffix.lower()
    if mime == SHEET and allow_manifest:
        table = check(client.get(url + "/export", params={"mimeType": "text/csv"}))
        rows = csv.DictReader(io.StringIO(table.text.lstrip("\ufeff")))
        return import_manifest(client, rows, folder)
    if mime == DRAWING:
        fetch, params, suffix = url + "/export", {"mimeType": "image/png"}, ".png"
    else:
        fetch, params = url, {"alt": "media"}
    if suffix not in SUPPORTED_IMAGE_EXTENSIONS | (
        {".zip", ".xlsx", ".csv"} if allow_manifest else set()
    ):
        raise ValueError(
            "Select an image, ZIP, Drawing, or spreadsheet with a drive_file_id column."
        )
    clean = re.sub(r"[^\w .-]", "_", Path(name).stem)[:80].rstrip(". ") or "image"
    dest = folder / f"{file_id}_{clean}{suffix}"
    with client.stream("GET", fetch, params=params) as response:
        check(response)
        total = 0
        with dest.open("wb") as out:
            for chunk in response.iter_bytes(1024 * 1024):
                total += len(chunk)
                if total > (
                    16 * 1024**2 if suffix in {".csv", ".xlsx"} else 32 * 1024**3
                ):
                    raise ValueError("Drive file exceeds the import limit.")
                out.write(chunk)
    if suffix == ".csv":
        with dest.open(encoding="utf-8-sig") as stream:
            return import_manifest(client, csv.DictReader(stream), folder)
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(dest, read_only=True, data_only=True)
        try:
            rows = book.active.values
            header = next(rows, ())
            return import_manifest(
                client, (dict(zip(header, row)) for row in rows), folder
            )
        finally:
            book.close()
    return dest


def import_manifest(client, rows, folder):
    ids = []
    for row in rows:
        value = str(row.get("drive_file_id") or "").strip()
        if not FILE_ID.fullmatch(value):
            raise ValueError("Each spreadsheet row needs a valid drive_file_id.")
        ids.append(value)
        if len(ids) > 500:
            raise ValueError("Use up to 500 image references per spreadsheet.")
    if not ids:
        raise ValueError("The spreadsheet has no image references.")
    for value in dict.fromkeys(ids):
        download_file(client, value, folder, allow_manifest=False)
    return folder


def drive_import(client, file_id, root):
    root.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=root) as temporary:
        stage = Path(temporary)
        path = download_file(client, file_id, stage)
        # Use a stable location per Drive file and content, so retries deduplicate.
        digest = hashlib.sha256()
        for file in sorted(stage.iterdir()):
            digest.update(file.name.encode())
            with file.open("rb") as stream:
                digest.update(hashlib.file_digest(stream, "sha256").digest())
        dest = root / digest.hexdigest()
        if not dest.exists():
            stage.rename(dest)
        return dest if path == stage else dest / path.name


def export_catalog(client, scenes):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["scene_id", "source", "category", "dataset", "date"])
    for s in scenes:
        values = [
            s["id"],
            s["source_id"],
            s["metadata"].get("category", ""),
            s["metadata"].get("dataset", ""),
            s["acquisition_date"],
        ]
        writer.writerow(
            [
                "'" + v
                if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                else v
                for v in values
            ]
        )
    return export_file(
        client,
        "GeoSearch imagery catalog",
        SHEET,
        "text/csv",
        stream.getvalue().encode("utf-8"),
    )


def export_file(client, name, kind, media_type, content):
    from urllib.parse import urlparse

    meta = {"name": name, "mimeType": kind}
    start = check(
        client.post(
            UPLOAD,
            params={"uploadType": "resumable", "fields": "id,webViewLink"},
            json=meta,
            headers={"X-Upload-Content-Type": media_type},
        )
    )
    location = start.headers["location"]
    parsed = urlparse(location)
    if parsed.scheme != "https" or parsed.hostname != "www.googleapis.com":
        raise HTTPException(502, "Unexpected Google upload location.")
    result = check(
        client.put(location, content=content, headers={"Content-Type": media_type})
    ).json()
    return {
        "url": result.get("webViewLink")
        or f"https://drive.google.com/open?id={result['id']}"
    }
