from pathlib import Path

from app.ingestion.descriptions import infer_semantic_tags


def test_published_classes_are_not_relabelled_by_generic_words():
    tags = infer_semantic_tags(Path("industrial.jpg"), {
        "category": "Industrial", "label_source": "published dataset",
        "description": "industrial buildings", "semantic_tags": ["industrial", "buildings"],
    })
    assert "Residential" not in tags


def test_seasonal_does_not_imply_sea():
    tags = infer_semantic_tags(Path("crop.jpg"), {"description": "seasonal agricultural fields"})
    assert "SeaLake" not in tags
