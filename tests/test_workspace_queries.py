from PIL import Image

from app import street_map
from app.conversation import assistant, speech
from tests.conftest import write_scene


def test_search_snapshot_refreshes_after_ingest_and_label_edit(services, settings):
    metadata = services.metadata
    first, _ = metadata.search_snapshot()
    path = write_scene(settings.raw_dir / "area_2023-01-15.png")
    services.ingest.ingest_scene(path, trigger_change=False)
    after, tiles = metadata.search_snapshot()
    assert len(after) == len(first) + 1 and tiles
    key = next(k for k in after if k not in first)
    metadata.refresh_scene_metadata(
        key,
        {**after[key]["metadata"], "category": "River", "label_source": "published"},
    )
    changed, _ = metadata.search_snapshot()
    assert changed[key]["metadata"]["category"] == "River"
    assert metadata.labeled_scenes("River", 5)[0]["id"] == key


def test_simple_searches_and_low_detail_answers_skip_llm(monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("Unexpected language model call")

    monkeypatch.setattr(assistant, "ollama", unexpected)
    assert assistant.interpret("Show me houses", "") == "residential houses"
    assert "winding river" in assistant.interpret("Find a winding river", "")
    result = assistant.visible_observation(
        Image.new("RGB", (256, 256), "red"), "What buildings are visible?"
    )
    assert "red" in result and "too little detail" in result


def test_street_answers_use_the_correct_layer_and_scope(monkeypatch):
    monkeypatch.setattr(
        street_map, "tile_template", lambda _: "https://test/{z}/{x}/{y}"
    )
    monkeypatch.setattr(
        street_map,
        "features",
        lambda _: {
            "transportation_name": [("Station Road", "primary", "")],
            "poi": [("City Clinic", "hospital", ""), ("North School", "school", "")],
        },
    )
    result = street_map.street_answer(
        19.055, 72.8692, 14, "Which hospitals are mapped?"
    )
    assert "City Clinic" in result["answer"] and "North School" not in result["answer"]
    assert (
        "19.05500"
        in street_map.street_answer(19.055, 72.8692, 14, "coordinates")["answer"]
    )
    assert (
        "no live traffic"
        in street_map.street_answer(19.055, 72.8692, 14, "traffic")["answer"]
    )


def test_explicit_private_hindi_uses_local_translation_and_voice(monkeypatch):
    def translate(text, source, target, key):
        assert (source, target, key) == ("en-IN", "hi-IN", None)
        return "हाँ, आइए देखें।"

    monkeypatch.setattr(speech, "sarvam_key", lambda: 1 / 0)
    monkeypatch.setattr(speech, "translate_line", translate)
    monkeypatch.setattr(speech, "local_hindi", lambda line: line.encode())
    wav, provider, language = speech.synthesize_reply("Let's look.", True, "hi-IN")
    assert (provider, language) == ("local-hindi", "hi-IN") and "हाँ" in wav.decode()
