from io import BytesIO
import wave
import os

import pytest
from fastapi import HTTPException
from PIL import Image
from app import live_map as maps
from app.conversation.speech import spoken_wav


def test_place_requests_preserve_names_and_validate_coordinates(monkeypatch):
    monkeypatch.setattr(maps, "lookup", lambda name, hour: [name])
    assert maps.places(
        "Can you show me the latest satellite imagery of New Delhi?"
    ) == ["New Delhi"]
    assert maps.places("Show me a map of 0, 0")[0]["lon"] == 0
    with pytest.raises(HTTPException) as invalid:
        maps.places("93, 181")
    assert invalid.value.status_code == 422


def test_inspection_uses_displayed_observation_native_zoom_and_correct_tile(
    monkeypatch,
):
    layer = {
        "key": "daily",
        "name": "VIIRS",
        "start": "2024-01-01",
        "latest": "2026-11-25",
        "max_zoom": 9,
        "template": "https://fixture/{time}/{z}/{y}/{x}",
    }
    monkeypatch.setattr(maps, "layers", lambda: {"layers": [layer]})
    calls = []
    source = Image.new("RGB", (8, 8), "blue")
    source.putpixel((1, 1), (255, 255, 255))
    buf = BytesIO()
    source.save(buf, format="PNG")
    import httpx

    def tile(url, **kwargs):
        calls.append(url)
        return httpx.Response(
            200, content=buf.getvalue(), request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(maps.httpx, "get", tile)
    monkeypatch.setattr(maps, "visible_observation", lambda image, q: "Observed")
    data = maps.Inspection(
        question="What is visible?",
        lat=0,
        lon=0,
        zoom=12,
        layer="daily",
        time="2026-11-24",
    )
    result = maps.inspect_tile(data)
    assert calls == ["https://fixture/2026-11-24/9/256/256"]
    assert result["tile_url"] == calls[0] and result["answer"] == "Observed"
    for stamp in ("2026-11-26", "2024-02-30", "2026-11-24T01:00:00Z"):
        with pytest.raises(HTTPException):
            maps.inspect_tile(data.model_copy(update={"time": stamp}))
    assert len(calls) == 1


@pytest.mark.skipif(os.name != "nt", reason="Windows SAPI voice")
def test_local_speech_is_a_playable_wave():
    with wave.open(BytesIO(spoken_wav("Hello from Pip."))) as sound:
        assert (
            sound.getnchannels() == 1 and sound.getnframes() > sound.getframerate() / 4
        )
