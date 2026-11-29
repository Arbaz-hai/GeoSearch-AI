"""Backfill the region collection from an existing catalog before starting the server."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.index.metadata_store import MetadataStore
from app.index.regions import RegionIndex
from app.settings import load_settings

if __name__ == "__main__":
    settings = load_settings()
    index = RegionIndex(settings)
    if not index.staged:
        raise SystemExit("Run scripts/stage_assistant.py first.")
    scenes = MetadataStore(settings.database_path).list_scenes()
    for i in range(0, len(scenes), 16):
        index.add(scenes[i : i + 16])
        if i % 160 == 0:
            print(f"{min(i + 16, len(scenes))}/{len(scenes)}", flush=True)
    print("Indexed", len(scenes), "scenes")
