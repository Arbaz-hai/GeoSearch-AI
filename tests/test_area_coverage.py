from types import SimpleNamespace

import numpy as np
from PIL import Image

from app.pipelines.area_coverage import (
    BUILDING, OTHER, PERSON, UNCERTAIN, VEGETATION, CoverageEngine,
    image_report, pair_report, people_mask,
)

def test_change_and_net_share_have_different_denominators():
    first = np.array([[BUILDING, VEGETATION, PERSON, UNCERTAIN], [OTHER] * 4], np.uint8)
    last = np.array([[VEGETATION, BUILDING, PERSON, OTHER], [OTHER] * 4], np.uint8)
    report, changed = pair_report(first, last, "aerial")
    assert changed.sum() == 2
    assert report["class_changed_pct"] == report["building_changed_pct"] == 25
    assert report["comparable_pct"] == 87.5
    buildings = next(row for row in report["rows"] if row["label"] == "Buildings")
    assert (buildings["before"], buildings["after"], buildings["delta"]) == (12.5, 12.5, 0)
    assert sum(row["pct"] for row in image_report(first, "aerial")["rows"]) == 100

def test_duplicate_boxes_use_union_of_visible_masks_and_remove_letterbox():
    class Session:
        def get_inputs(self):
            return [SimpleNamespace(name="input")]

        def run(self, names, inputs):
            rows = np.zeros((2, 116), np.float32)
            rows[:, :5] = [320, 320, 640, 320, .8]
            rows[:, 84] = 1
            proto = np.zeros((1, 32, 160, 160), np.float32)
            proto[0, 0, :, :80] = 1
            proto[0, 0, :, 80:] = -1
            return rows.T[None], proto

    mask = people_mask(Session(), Image.new("RGB", (128, 64)))
    assert mask.shape == (64, 128)
    assert mask[:, :64].all() and not mask[:, 64:].any()

def test_low_detail_abstains_and_missing_models_preserve_pixel_comparison(tmp_path):
    engine = CoverageEngine(tmp_path)
    assert engine.mask(Image.new("RGB", (64, 64)), "aerial")[0] is None
    assert "contrast" in engine.mask(Image.new("RGB", (128, 128)), "street")[1]
    varied = np.tile(np.arange(128, dtype=np.uint8), (128, 1))
    assert "unavailable" in engine.mask(Image.fromarray(varied).convert("RGB"), "street")[1]


def test_native_tiles_cover_odd_rectangles(monkeypatch):
    from app.pipelines import area_coverage
    arr = np.random.default_rng(4).integers(0, 255, (607, 931, 3), dtype=np.uint8)
    monkeypatch.setattr(area_coverage, "terrain_mask", lambda session, image, view: np.asarray(image)[:, :, 0])
    stitched = area_coverage.classified_frame(None, Image.fromarray(arr), "aerial")
    np.testing.assert_array_equal(stitched, arr[:, :, 0])


def test_area_metadata_persists_both_perspectives(services, settings):
    from tests.conftest import write_scene
    record = services.ingest.ingest_scene(write_scene(settings.raw_dir / "scene.png"), trigger_change=False)["scene"]
    for view in ("aerial", "street"):
        services.metadata.save_area_coverage(record["id"], view, {"view": view, "rows": []})
    meta = services.metadata.get_scene(record["id"])["metadata"]
    assert set(meta["area_coverage"]) == {"aerial", "street"}
    assert meta["description"] == record["metadata"]["description"]


def test_mapped_area_clips_buffers_and_merges_overlapping_buildings(monkeypatch):
    import mapbox_vector_tile
    from shapely.geometry import box
    from app import street_map
    buildings = [{"geometry": box(-1024, 0, 1024, 4096), "properties": {}},
                 {"geometry": box(0, 0, 2048, 4096), "properties": {}}]
    payload = mapbox_vector_tile.encode([{"name": "building", "features": buildings}])
    monkeypatch.setattr(street_map, "tile_bytes", lambda url: payload)
    assert street_map.mapped_area("fixture-tile") == {"Buildings": 50, "Vegetation": 0, "Water": 0}

