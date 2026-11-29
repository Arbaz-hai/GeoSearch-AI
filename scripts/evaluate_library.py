"""Measure the installed local baseline without claiming neural-model accuracy."""
from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import create_services
from app.settings import load_settings


def main():
    settings = load_settings()
    services = create_services(settings)
    scenes = {s["id"]: s for s in services.metadata.list_scenes()}
    groups = defaultdict(list)
    for scene in scenes.values():
        if scene["metadata"].get("dataset") == "EuroSAT RGB":
            groups[scene["metadata"]["category"]].append(scene)
    if not groups:
        raise SystemExit("Stage EuroSAT first: python scripts/stage_eurosat.py")
    checks = []
    precisions = []
    for category, members in sorted(groups.items()):
        started = time.perf_counter()
        hits = services.search.search_text(category, limit=10)
        precision = sum(h["category"] == category for h in hits) / max(1, len(hits))
        checks.append({"query": category, "label_lookup_precision_at_10": precision,
                       "latency_ms": round((time.perf_counter() - started) * 1000, 1)})
        for scene in sorted(members, key=lambda s: s["source_id"])[:2]:
            hits = services.search.find_similar_to_scene(scene["id"], limit=10)
            assert all(h["scene_id"] != scene["id"] for h in hits)
            precisions.append(sum(h["category"] == category for h in hits) / max(1, len(hits)))
    tiles = services.metadata.list_tiles()
    complete = sum(bool(services.vectors.get(settings.semantic_collection, tile["semantic_point_id"]))
                   and bool(services.vectors.get(settings.visual_collection, tile["visual_point_id"])) for tile in tiles)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scene_count": len(scenes), "tile_count": len(tiles), "complete_vector_pairs": complete,
        "preview_files_present": sum(Path(s["metadata"]["preview_path"]).is_file() for s in scenes.values()),
        "categories": {key: len(value) for key, value in sorted(groups.items())},
        "active_text_encoder": services.text_encoder.backend, "vector_backend": services.vectors.backend,
        "label_lookup_checks": checks,
        "image_retrieval": {"queries": len(precisions), "same_class_precision_at_10": round(float(np.mean(precisions)), 4),
                            "protocol": "First two source IDs per class; exclude query itself; class labels used only for scoring."},
        "limitations": ["Label lookup checks use searchable supplied labels and are NOT zero-shot semantic accuracy.",
                        "Image result is a small deterministic in-library baseline, not a held-out estimate.",
                        "No temporal accuracy was measured: EuroSAT RGB does not supply time-matched pairs.",
                        "Foundation model weights are not installed; no neural-model performance is claimed."],
    }
    target = settings.root_dir / "docs" / "library-evaluation.json"
    target.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
