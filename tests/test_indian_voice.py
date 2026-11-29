import base64
from io import BytesIO
import wave

import httpx
import pytest

from app.conversation import assistant, speech


def test_private_speech_never_contacts_sarvam(monkeypatch):
    monkeypatch.setattr(
        speech,
        "sarvam_key",
        lambda: pytest.fail("Private playback accessed credentials"),
    )
    monkeypatch.setattr(speech, "spoken_wav", lambda line, lang: (line, lang))
    audio, provider, lang = speech.synthesize_reply("Observation · 2026-11-25", True)
    assert audio == ("Observation. 25 November 2026", "en-IN")
    assert (provider, lang) == ("device", "en-IN")


def test_hindi_voice_and_provider_fallback(monkeypatch):
    out = BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(b"\x00\x00" * 24)
    data = out.getvalue()
    monkeypatch.setattr(speech, "sarvam_key", lambda: "test")

    def sarvam(url, *, json, **kwargs):
        assert json["target_language_code"] == "hi-IN" and json["speaker"] == "priya"
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"audios": [base64.b64encode(data).decode()]},
        )

    monkeypatch.setattr(speech.httpx, "post", sarvam)
    assert speech.synthesize_reply("नमस्ते", False) == (data, "sarvam-priya", "hi-IN")
    monkeypatch.setattr(
        speech.httpx,
        "post",
        lambda url, **kw: httpx.Response(429, request=httpx.Request("POST", url)),
    )
    monkeypatch.setattr(speech, "spoken_wav", lambda line, lang: b"fallback")
    assert speech.synthesize_reply("Hello", False) == (b"fallback", "device", "en-IN")


def test_multilingual_requests_and_grounded_followup(monkeypatch):
    monkeypatch.setattr(
        assistant, "ollama", lambda *args: pytest.fail("Unexpected model call")
    )
    assert assistant.interpret("Mujhe ghar dikhao!", "") == "residential houses"
    assert assistant.interpret("मुझे नदी की तस्वीरें दिखाओ।", "") == "river"
    from types import SimpleNamespace

    records = {"y": {"scene_id": "y", "metadata": {"category": "River"}}}
    services = SimpleNamespace(metadata=SimpleNamespace(get_scene=records.get))
    result = assistant.answer(
        services, "What's the label on the second image?", None, "", dict, ["x", "y"]
    )
    assert result["answer"] == "The source label is River."
    assert result["matches"][0]["scene_id"] == "y"
    assert not assistant.answer(
        services, "Read the fifth one", None, "", dict, ["x", "y"]
    )["matches"]
