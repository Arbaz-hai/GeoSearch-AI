"""Download the official EuroSAT RGB release and index a reproducible subset.

The full archive is retained locally. RGB JPEGs contain no usable acquisition
dates or geographic transforms: neither is manufactured during ingestion.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import sys
import urllib.request
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

URL = "https://zenodo.org/records/7711810/files/EuroSAT_RGB.zip?download=1"
MD5 = "f46e308c4d50d4bf32fedad2d3d62f3b"
LABELS = {
    "AnnualCrop": ("Annual crop", "seasonal cropland agricultural fields farmland"),
    "Forest": ("Forest", "trees woodland forest canopy"),
    "HerbaceousVegetation": ("Herbaceous vegetation", "grassland natural vegetation meadow"),
    "Highway": ("Highway", "road highway transport infrastructure"),
    "Industrial": ("Industrial", "industrial buildings factory warehouses"),
    "Pasture": ("Pasture", "pasture grazing grassland agricultural land"),
    "PermanentCrop": ("Permanent crop", "orchards vineyards perennial crops farmland"),
    "Residential": ("Residential", "residential buildings houses urban neighborhood"),
    "River": ("River", "river freshwater water channel"),
    "SeaLake": ("Sea & lake", "sea lake open water coastline"),
}


def stage(per_class: int = 100, download_only: bool = False, refresh_embeddings: bool = False, refresh_metadata: bool = False) -> dict:
    from app.settings import load_settings

    settings = load_settings()
    archive = settings.data_dir / "downloads" / "EuroSAT_RGB.zip"
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        temporary = archive.with_suffix(".part")
        print("Downloading official EuroSAT RGB archive (94.7 MB)", flush=True)
        request = urllib.request.Request(URL, headers={"User-Agent": "GeoSearch/3.0"})
        with urllib.request.urlopen(request, timeout=120) as response, temporary.open("wb") as out:
            shutil.copyfileobj(response, out)
        temporary.replace(archive)
    digest = hashlib.md5(archive.read_bytes()).hexdigest()
    if digest != MD5:
        raise ValueError(f"EuroSAT checksum mismatch: {digest}; expected {MD5}. Remove the archive and retry.")
    print("Official archive checksum verified.", flush=True)
    if download_only:
        return {"archive": str(archive), "md5": digest}

    from app.services import create_services

    services = create_services(settings)
    counts: Counter = Counter()
    errors = []
    selected = []
    with services.vectors.batch(), zipfile.ZipFile(archive) as bundle:
        members = [n for n in bundle.namelist() if n.lower().endswith(".jpg")]
        for category, (label, tags) in LABELS.items():
            candidates = sorted(n for n in members if Path(n).parent.name == category)
            random.Random(42).shuffle(candidates)
            for member in candidates[:per_class] if per_class else candidates:
                source = settings.raw_dir / "eurosat" / category / Path(member).name
                source.parent.mkdir(parents=True, exist_ok=True)
                if not source.exists():
                    source.write_bytes(bundle.read(member))
                metadata = {
                    "dataset": "EuroSAT RGB", "category": label, "title": label,
                    "description": f"{label}. {tags}. EuroSAT reference class label.",
                    "semantic_tags": tags.split(), "sensor": "Sentinel-2 RGB",
                    "acquisition_date": "", "georeferenced": False,
                    "skip_quality_mask": True, "resolution": "10 m", "bands": "RGB",
                    "source_url": "https://zenodo.org/records/7711810",
                    "license": "See EuroSAT / Copernicus Sentinel data terms",
                    "label_source": "EuroSAT published class", "temporal_eligible": False,
                }
                source.with_suffix(".geo.json").write_text(json.dumps({
                    "bounds": [], "crs": "", "metadata": metadata,
                }, indent=2), encoding="utf-8")
                try:
                    result = services.ingest.ingest_scene(source, trigger_change=False)
                    if refresh_metadata and result["status"] == "duplicate":
                        from app.ingestion.descriptions import describe_scene
                        description, refreshed_tags = describe_scene(source, "", "Sentinel-2 RGB", metadata)
                        updated = {**result["scene"]["metadata"], **metadata, "description": description, "semantic_tags": refreshed_tags}
                        services.metadata.refresh_scene_metadata(result["scene"]["id"], updated)
                        for tile in services.metadata.list_tiles(result["scene"]["id"]):
                            for collection, point_id in [(settings.semantic_collection, tile["semantic_point_id"]),
                                                         (settings.visual_collection, tile["visual_point_id"])]:
                                point = services.vectors.get(collection, point_id)
                                if point:
                                    point["payload"].update(description=description, semantic_tags=refreshed_tags)
                    if refresh_embeddings and result["status"] == "duplicate":
                        from app.ingestion.tiler import read_scene
                        tile = services.metadata.list_tiles(result["scene"]["id"])[0]
                        point = services.vectors.get(settings.semantic_collection, tile["semantic_point_id"])
                        embedding = services.text_encoder.encode_image(read_scene(source).image)
                        services.vectors.upsert(settings.semantic_collection, tile["semantic_point_id"], embedding.vector, point["payload"])
                    counts[result["status"]] += 1
                    selected.append({"file": member, "category": label, "scene_id": result["scene"]["id"]})
                except Exception as error:
                    errors.append({"file": member, "error": str(error)})
            print(f"{label}: {min(per_class or len(candidates), len(candidates))} selected; {sum(counts.values())} processed", flush=True)
    manifest = {
        "dataset": "EuroSAT RGB", "url": URL, "doi": "10.5281/zenodo.7711810",
        "archive_md5": digest, "archive_samples": len(members), "seed": 42,
        "per_class": per_class, "selected_count": len(selected), "counts": dict(counts),
        "staged_at": datetime.now(timezone.utc).isoformat(),
        "limits": "RGB subset; no acquisition dates or coordinates supplied. Not a temporal-change benchmark.",
        "selected": selected, "errors": errors,
    }
    destination = settings.data_dir / "eurosat-manifest.json"
    destination.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in manifest.items() if k != "selected"}, indent=2))
    if errors:
        raise RuntimeError(f"{len(errors)} scenes failed. See {destination}")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-class", type=int, default=100, help="Samples per class; 0 imports all 27,000.")
    parser.add_argument("--download-only", action="store_true")
    parser.add_argument("--refresh-embeddings", action="store_true", help="Rebuild image vectors after changing the encoder.")
    parser.add_argument("--refresh-metadata", action="store_true", help="Refresh labels and descriptions from the dataset sidecars.")
    args = parser.parse_args()
    if args.per_class < 0:
        parser.error("--per-class must be non-negative")
    stage(args.per_class, args.download_only, args.refresh_embeddings, args.refresh_metadata)
