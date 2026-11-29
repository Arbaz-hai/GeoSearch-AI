"""World place search and dated NASA imagery for the map workspace."""

import math
import os
import re
import time
import xml.etree.ElementTree as ET
from functools import lru_cache
from datetime import datetime
from io import BytesIO
from threading import Lock

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from PIL import Image
from pydantic import BaseModel, Field

from app.conversation.assistant import visible_observation
from app.workspace_api import same_origin
from app.street_map import area_question, street_answer

router = APIRouter(prefix="/api/map", dependencies=[Depends(same_origin)])
GIBS = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best"
NS = {"w": "http://www.opengis.net/wmts/1.0", "o": "http://www.opengis.net/ows/1.1"}
LAYERS = {
    "daily": (
        "VIIRS_NOAA20_CorrectedReflectance_TrueColor",
        "NOAA-20 · Daily true color",
    ),
    "east": ("GOES-East_ABI_GeoColor", "GOES East · Americas"),
    "west": ("GOES-West_ABI_GeoColor", "GOES West · Pacific"),
    "asia": ("Himawari_AHI_Band13_Clean_Infrared", "Himawari · Asia-Pacific infrared"),
}
_catalog_lock = Lock()
_cached = []
_checked = 0


def parse_layers(xml):
    result = []
    by_id = {v[0]: (k, v[1]) for k, v in LAYERS.items()}
    for layer in ET.fromstring(xml).findall(".//w:Layer", NS):
        identifier = layer.findtext("o:Identifier", namespaces=NS)
        if identifier not in by_id:
            continue
        key, title = by_id[identifier]
        dimension = layer.find("w:Dimension", NS)
        matrix = layer.findtext("w:TileMatrixSetLink/w:TileMatrixSet", namespaces=NS)
        if (
            dimension is None
            or not matrix
            or not re.fullmatch(r"GoogleMapsCompatible_Level\d+", matrix)
        ):
            continue
        latest = dimension.findtext("w:Default", namespaces=NS)
        periods = [p.text for p in dimension.findall("w:Value", NS) if p.text]
        if not latest or not periods:
            continue
        extension = "jpeg" if key == "daily" else "png"
        result.append(
            {
                "key": key,
                "name": title,
                "latest": latest,
                "start": periods[0][:10],
                "max_zoom": int(matrix.split("Level")[-1]),
                "template": f"{GIBS}/{identifier}/default/{{time}}/{matrix}/{{z}}/{{y}}/{{x}}.{extension}",
            }
        )
    if not result:
        raise ValueError("NASA did not publish any supported layers.")
    return sorted(result, key=lambda item: list(LAYERS).index(item["key"]))


@router.get("/layers")
def layers():
    global _cached, _checked
    with _catalog_lock:
        if _cached and time.monotonic() - _checked < 300:
            return {"layers": _cached, "stale": False}
        try:
            response = httpx.get(f"{GIBS}/1.0.0/WMTSCapabilities.xml", timeout=16)
            response.raise_for_status()
            _cached = parse_layers(response.content)
            _checked = time.monotonic()
        except (httpx.HTTPError, ET.ParseError, ValueError) as exc:
            if _cached:
                return {"layers": _cached, "stale": True}
            raise HTTPException(
                503,
                "NASA imagery is temporarily unavailable. Street maps are still available.",
            ) from exc
    return {"layers": _cached, "stale": False}


def place_phrase(q):
    text = q.strip().strip("?!").strip()
    text = re.sub(
        r"^(?:(?:please|can you|could you)\s+)*(?:(?:take me to|where is|where's|locate|find|fly to|zoom (?:in )?to|show(?: me)?|search for|i want to see)\s+)",
        "",
        text,
        flags=re.I,
    )
    text = re.sub(
        r"^(?:a |the )?(?:(?:latest|live|recent|satellite|street|weather)\s+)*(?:map|view|imagery|images?|photos?)\s+(?:of|over|near|around|in|for)\s+",
        "",
        text,
        flags=re.I,
    )
    return re.sub(r"\s+on (?:the |a )?map$", "", text, flags=re.I).strip()


@lru_cache(maxsize=512)
def lookup(query, hour):
    headers = {"User-Agent": "GeoSearch-Imagery/2.1"}
    try:
        response = httpx.get(
            os.getenv("GEOSEARCH_PHOTON_URL", "https://photon.komoot.io/api"),
            params={"q": query, "limit": 5},
            headers=headers,
            timeout=8,
        )
        response.raise_for_status()
        places = []
        for feature in response.json()["features"]:
            p = feature["properties"]
            lon, lat = feature["geometry"]["coordinates"][:2]
            name = ", ".join(
                dict.fromkeys(
                    str(v)
                    for v in [
                        p.get("name") or p.get("street"),
                        p.get("city"),
                        p.get("state"),
                        p.get("country"),
                    ]
                    if v
                )
            )
            if name:
                places.append(
                    {
                        "name": name,
                        "lat": lat,
                        "lon": lon,
                        "source": "OpenStreetMap / Photon",
                    }
                )
        if places:
            return places
    except (ValueError, KeyError, httpx.HTTPError):
        pass
    response = httpx.get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": query, "count": 5, "language": "en"},
        timeout=8,
    )
    response.raise_for_status()
    return [
        {
            "name": ", ".join(
                dict.fromkeys(
                    v for v in [p["name"], p.get("admin1"), p.get("country")] if v
                )
            ),
            "lat": p["latitude"],
            "lon": p["longitude"],
            "source": "GeoNames / Open-Meteo",
        }
        for p in response.json().get("results", [])
    ]


@router.get("/places")
def places(q: str = Query(min_length=1, max_length=240)):
    query = place_phrase(q)
    if not query:
        raise HTTPException(422, "Enter a place name or latitude and longitude.")
    pair = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)", query)
    if pair:
        lat, lon = map(float, pair.groups())
        if abs(lat) > 90 or abs(lon) > 180:
            raise HTTPException(
                422, "Latitude must be within ±90° and longitude within ±180°."
            )
        return [
            {"name": query, "lat": lat, "lon": lon, "source": "Entered coordinates"}
        ]
    try:
        return lookup(query, int(time.time() // 3600))
    except (ValueError, KeyError, httpx.HTTPError) as exc:
        raise HTTPException(
            503, "Place search is unavailable. You can enter coordinates directly."
        ) from exc


class Inspection(BaseModel):
    question: str = Field(min_length=1, max_length=600)
    lat: float = Field(ge=-85.051129, le=85.051129)
    lon: float = Field(ge=-180, le=180)
    zoom: int = Field(ge=0, le=19)
    layer: str = Field(max_length=12)
    time: str = Field("", pattern=r"^(?:\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}Z)?)?$")


@router.post("/inspect")
def inspect_tile(body: Inspection):
    if body.layer == "street":
        try:
            return street_answer(body.lat, body.lon, body.zoom, body.question)
        except (ValueError, KeyError, IndexError, httpx.HTTPError) as exc:
            raise HTTPException(
                503,
                "Street map records could not be loaded. Try again or ask for the coordinates.",
            ) from exc
    spec = next((x for x in layers()["layers"] if x["key"] == body.layer), None)
    try:
        datetime.fromisoformat(body.time)
    except ValueError as exc:
        raise HTTPException(422, "Enter a valid observation date.") from exc
    if (
        not spec
        or len(spec["latest"]) != len(body.time)
        or not spec["start"] <= body.time <= spec["latest"]
    ):
        raise HTTPException(422, "Choose an available layer and observation time.")
    z = min(body.zoom, spec["max_zoom"])
    n = 2**z
    x = min(n - 1, max(0, int((body.lon + 180) / 360 * n)))
    y = min(
        n - 1,
        max(
            0, int((1 - math.asinh(math.tan(math.radians(body.lat))) / math.pi) * n / 2)
        ),
    )
    url = spec["template"].format(time=body.time, z=z, x=x, y=y)
    if area_question(body.question) and re.search(r"building|vegetation|people|human|roads?|इमारत|वनस्पति|हरियाली|लोग|सड़क", body.question, re.I):
        return {"answer": "This satellite layer is too coarse to measure those classes reliably. Open the street map at street level for mapped footprints, or compare high-resolution imagery for visible area shares.",
                "tile_url": url, "time": body.time, "layer": spec["name"]}
    try:
        r = httpx.get(url, timeout=14)
        r.raise_for_status()
        with Image.open(BytesIO(r.content)) as image:
            rgba = image.convert("RGBA")
            if (
                rgba.getchannel("A").getbbox() is None
                or max(hi - lo for lo, hi in rgba.convert("RGB").getextrema()) < 3
            ):
                raise HTTPException(
                    422,
                    "No usable imagery at the map center for this observation. Try an earlier date or a different layer.",
                )
            rgb = Image.new("RGB", rgba.size, (25, 30, 34))
            rgb.paste(rgba, mask=rgba.getchannel("A"))
    except (httpx.HTTPError, OSError) as exc:
        raise HTTPException(503, "The satellite tile could not be loaded.") from exc
    try:
        observation = visible_observation(
            rgb,
            f"This is a {spec['name']} satellite tile. Describe only what the pixels support. For weather avoid forecasts. User question: {body.question}",
        )
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise HTTPException(
            503,
            "The local vision model is unavailable. The map is still available to explore.",
        ) from exc
    return {
        "answer": observation,
        "tile_url": url,
        "time": body.time,
        "layer": spec["name"],
    }
