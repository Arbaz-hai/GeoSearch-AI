"""Answer street-map questions from attributes in the OpenMapTiles tile at the crosshair."""

import math
import re
import time
from functools import lru_cache

import httpx
import mapbox_vector_tile

ORIGIN = "https://tiles.openfreemap.org"


@lru_cache(maxsize=2)
def tile_template(day):
    response = httpx.get(ORIGIN + "/planet", timeout=8)
    response.raise_for_status()
    url = response.json()["tiles"][0]
    if not re.fullmatch(
        r"https://tiles\.openfreemap\.org/planet/[\w-]+/\{z\}/\{x\}/\{y\}\.pbf", url
    ):
        raise ValueError("Unknown street tile format")
    return url


@lru_cache(maxsize=96)
def tile_bytes(url):
    response = httpx.get(url, timeout=10)
    response.raise_for_status()
    return response.content


@lru_cache(maxsize=96)
def features(url):
    decoded = mapbox_vector_tile.decode(tile_bytes(url))
    return {
        layer: [
            (
                p.get("name:en") or p.get("name") or p.get("ref") or "",
                str(p.get("class") or ""),
                str(p.get("subclass") or ""),
            )
            for item in data["features"]
            if (p := item["properties"])
        ]
        for layer, data in decoded.items()
        if layer
        in {
            "transportation_name",
            "poi",
            "park",
            "water_name",
            "waterway",
            "place",
            "landuse",
        }
    }


def area_question(question):
    return bool(re.search(r"percent|%|breakdown|coverage|how much|proportion|fraction|प्रतिशत|क्षेत्रफल|कितन", question, re.I))


@lru_cache(maxsize=64)
def mapped_area(url):
    from shapely import make_valid
    from shapely.geometry import box, shape
    from shapely.ops import unary_union

    decoded = mapbox_vector_tile.decode(tile_bytes(url))
    shares = {}
    for layer, name in (("building", "Buildings"), ("landcover", "Vegetation"), ("water", "Water")):
        data = decoded.get(layer, {})
        extent = data.get("extent", 4096)
        bounds = box(0, 0, extent, extent)
        polygons = []
        for feature in data.get("features", []):
            if layer == "landcover" and feature["properties"].get("class") not in {"wood", "grass", "farmland"}:
                continue
            if feature["geometry"]["type"] not in {"Polygon", "MultiPolygon"}:
                continue
            geometry = shape(feature["geometry"])
            if not geometry.is_valid:
                geometry = make_valid(geometry)
            polygons.append(geometry.intersection(bounds))
        shares[name] = round(unary_union(polygons).area * 100 / bounds.area, 2)
    return shares


def street_answer(lat, lon, zoom, question):
    z = min(14, zoom)
    n = 2**z
    x = max(0, min(n - 1, int((lon + 180) / 360 * n)))
    y = max(
        0,
        min(
            n - 1, int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) * n / 2)
        ),
    )
    result = {
        "layer": "OpenStreetMap street map",
        "time": "",
        "tile_url": f"https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "source_url": "https://openfreemap.org/",
        "answer": "",
    }
    q = question.casefold()
    if re.search(r"coordinates|latitude|longitude|निर्देशांक|अक्षांश", q):
        result["answer"] = f"The crosshair is at {lat:.5f}°, {lon:.5f}°."
        return result
    if re.search(
        r"traffic|congestion|open now|busy|safest|live camera|ट्रैफिक|भीड़|खुला है", q
    ):
        result["answer"] = (
            "This map contains recorded streets and places. It has no live traffic, opening status or camera feed for this spot."
        )
        return result
    if area_question(q) and z < 14:
        result["answer"] = "Zoom to street level (14 or closer) to measure mapped building, vegetation and water footprints in the tile."
        return result
    url = tile_template(int(time.time() // 86400)).format(z=z, x=x, y=y)
    if area_question(q):
        values = mapped_area(url)
        result["answer"] = ("Mapped shares of the source tile around the crosshair are " +
                            ", ".join(f"{name.lower()} {pct:g}%" for name, pct in values.items()) +
                            ". Vegetation includes mapped wood, grass and farmland. Mapping can be incomplete and layers may overlap. "
                            "People coverage requires a photograph.")
        return result
    data = features(url)
    groups = [
        (r"roads?|streets?|highways?|सड़क|सड़क", "Roads", ["transportation_name"], ""),
        (r"park|garden|पार्क|बगीच", "Parks", ["park", "poi", "landuse"], "park|garden"),
        (r"hospital|clinic|अस्पताल", "Healthcare", ["poi"], "hospital|clinic|health"),
        (
            r"school|college|university|विद्यालय|स्कूल",
            "Education",
            ["poi"],
            "school|college|university",
        ),
        (
            r"station|bus|train|metro|रेल|स्टेशन",
            "Transport stops",
            ["poi"],
            "station|bus|rail|subway|tram",
        ),
        (r"river|lake|water|नदी|झील", "Water features", ["water_name", "waterway"], ""),
        (
            r"restaurant|café|cafe|food|रेस्तरां",
            "Food and drink",
            ["poi"],
            "restaurant|cafe|fast_food",
        ),
    ]
    selected = [g for g in groups if re.search(g[0], q)]
    if not selected:
        selected = [groups[0], ("", "Places", ["place", "poi"], "")]
    lines = []
    for _, label, layers, kind in selected:
        names = dict.fromkeys(
            name
            for layer in layers
            for name, cls, sub in data.get(layer, [])
            if name
            and (not kind or re.search(kind, cls + " " + sub) or layer == "park")
        )
        if names:
            lines.append(label + ": " + ", ".join(list(names)[:4]) + ".")
    result["answer"] = (
        ("In the mapped tile around the crosshair. " + " ".join(lines))
        if lines
        else "I couldn’t find a named feature matching that request in this tile. Zoom in or move the crosshair to check another area."
    )
    return result
