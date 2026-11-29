import base64
import locale
import os
import re
import wave
from datetime import date
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import BoundedSemaphore
from threading import Lock

import httpx

_voice_slot = BoundedSemaphore(2)
_hindi_lock = Lock()


@lru_cache(maxsize=1)
def _hindi_voice():
    from app.settings import load_settings
    from piper import PiperVoice

    return PiperVoice.load(
        load_settings().model_dir / "hindi-voice" / "hi_IN-priyamvada-medium.onnx"
    )


def local_hindi(text):
    out = BytesIO()
    with _hindi_lock, wave.open(out, "wb") as audio:
        _hindi_voice().synthesize_wav(text, audio)
    return out.getvalue()


def voice_locale(text: str) -> str:
    for script, language in (
        (r"[\u0900-\u097f]", "hi-IN"),
        (r"[\u0980-\u09ff]", "bn-IN"),
        (r"[\u0a00-\u0a7f]", "pa-IN"),
        (r"[\u0a80-\u0aff]", "gu-IN"),
        (r"[\u0b00-\u0b7f]", "od-IN"),
        (r"[\u0b80-\u0bff]", "ta-IN"),
        (r"[\u0c00-\u0c7f]", "te-IN"),
        (r"[\u0c80-\u0cff]", "kn-IN"),
        (r"[\u0d00-\u0d7f]", "ml-IN"),
    ):
        if re.search(script, text):
            return language
    if re.search(
        r"\b(mujhe|dikhao|dikhaiye|dikhaao|dhanyavaad|namaste|dikhana|shukriya|kya hai|kaise ho)\b",
        text,
        re.I,
    ):
        return "hi-IN"
    return "en-IN"


def speech_text(text: str, language: str) -> str:
    text = re.sub(r"\bVisual interpretation:\s*", "", text).replace(" · ", ". ")
    if language != "en-IN":
        return re.sub(r"^इस खोज से", "हाँ, इस खोज से", text.strip())
    text = re.sub(r"^I found (?=\d+ images? that might match)", "Yeah, I found ", text)

    def read_date(match):
        try:
            day = date.fromisoformat(match[0])
        except ValueError:
            return match[0]
        return f"{day.day} {day:%B %Y}"

    return re.sub(r"\b\d{4}-\d{2}-\d{2}\b", read_date, text).strip()


def spoken_wav(text: str, language: str = "en-IN") -> bytes:
    """Render with an installed Windows voice, without opening an audio device."""
    if os.name != "nt":
        raise RuntimeError("Local speech rendering requires a Windows voice.")
    import pythoncom
    import win32com.client

    if not _voice_slot.acquire(timeout=1):
        raise RuntimeError("The voice is busy. Try Listen again.")
    try:
        pythoncom.CoInitialize()
        try:
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            installed = []
            for token in voice.GetVoices():
                for code in token.GetAttribute("Language").split(";"):
                    tag = locale.windows_locale.get(int(code, 16), "").replace("_", "-")
                    installed.append((tag.lower(), token))
            wanted = language.lower()
            match = next((token for tag, token in installed if tag == wanted), None)
            if match is None:
                match = next(
                    (
                        token
                        for tag, token in installed
                        if tag.split("-")[0] == wanted.split("-")[0]
                    ),
                    None,
                )
            if match is None:
                raise RuntimeError("No installed voice for this language.")
            voice.Voice = match
            stream = win32com.client.Dispatch("SAPI.SpMemoryStream")
            stream.Format.Type = 22
            voice.AudioOutputStream = stream
            voice.Speak(text, 16)  # SVSFIsNotXML: render all reply content as text.
            fmt = stream.Format.GetWaveFormatEx()
            output = BytesIO()
            with wave.open(output, "wb") as audio:
                audio.setparams(
                    (
                        fmt.Channels,
                        fmt.BitsPerSample // 8,
                        fmt.SamplesPerSec,
                        0,
                        "NONE",
                        "",
                    )
                )
                audio.writeframes(bytes(stream.GetData()))
            return output.getvalue()
        finally:
            pythoncom.CoUninitialize()
    finally:
        _voice_slot.release()


def sarvam_key():
    key = os.getenv("SARVAM_API_KEY")
    if key or os.name != "nt":
        return key
    path = Path(os.environ["LOCALAPPDATA"]) / "GeoSearch" / "speech.dpapi"
    if path.is_file():
        import win32crypt

        return win32crypt.CryptUnprotectData(
            bytes.fromhex(path.read_text()), None, None, None, 0
        )[1].decode("utf-16-le")


@lru_cache(maxsize=1)
def _hindi_translator():
    import ctranslate2
    import sentencepiece
    from app.settings import load_settings

    folder = load_settings().model_dir / "en-hi"
    return (
        ctranslate2.Translator(
            str(folder / "model"), device="cpu", compute_type="int8", intra_threads=3
        ),
        sentencepiece.SentencePieceProcessor(
            model_file=str(folder / "sentencepiece.model")
        ),
    )


def translate_line(text, source, target, key):
    if key:
        try:
            r = httpx.post(
                "https://api.sarvam.ai/translate",
                headers={"api-subscription-key": key},
                json={
                    "input": text,
                    "source_language_code": source,
                    "target_language_code": target,
                    "model": "sarvam-translate:v1",
                },
                timeout=10,
            )
            r.raise_for_status()
            translated = r.json()["translated_text"].strip()
            if translated and (
                target != "hi-IN" or re.search(r"[\u0900-\u097f]", translated)
            ):
                return translated
        except (httpx.HTTPError, KeyError, ValueError):
            pass
    if source == "en-IN" and target == "hi-IN":
        try:
            translator, tokenizer = _hindi_translator()
            sentences = re.split(r"(?<=[.!?])\s+", text.strip())
            parts = translator.translate_batch(
                [tokenizer.encode(s, out_type=str) for s in sentences], beam_size=3
            )
            result = " ".join(tokenizer.decode(p.hypotheses[0]) for p in parts)
            if re.search(r"[\u0900-\u097f]", result):
                return result
        except (RuntimeError, ValueError, OSError, ImportError):
            pass
    from app.conversation.assistant import ollama, structure

    name = "Hindi in Devanagari" if target == "hi-IN" else "English"
    data = ollama(
        [
            {
                "role": "system",
                "content": f"Translate the supplied text faithfully into conversational {name}. Preserve place names, numbers and uncertainty. Return only the translation in the text field.",
            },
            {"role": "user", "content": text},
        ],
        os.getenv("GEOSEARCH_QWEN_MODEL", "qwen3:0.6b"),
        structure({"text": {"type": "string"}}),
    )
    translated = data["text"].strip()
    if not translated or (
        target == "hi-IN" and not re.search(r"[\u0900-\u097f]", translated)
    ):
        raise ValueError("Hindi translation unavailable.")
    return translated


def synthesize_reply(text: str, local_only: bool, preference: str = "auto"):
    source = voice_locale(text)
    language = source if preference == "auto" else preference
    key = None if local_only else sarvam_key()
    if source != language:
        text = translate_line(text, source, language, key)
    line = speech_text(text, language)
    if key:
        try:
            response = httpx.post(
                "https://api.sarvam.ai/text-to-speech",
                headers={"api-subscription-key": key},
                json={
                    "text": line,
                    "target_language_code": language,
                    "model": "bulbul:v3",
                    "speaker": "priya",
                    "pace": 0.97,
                    "temperature": 0.7,
                    "speech_sample_rate": 24000,
                },
                timeout=20,
            )
            response.raise_for_status()
            wav = base64.b64decode(response.json()["audios"][0], validate=True)
            with wave.open(BytesIO(wav)) as audio:
                if not audio.getnframes():
                    raise ValueError("No speech returned.")
            return wav, "sarvam-priya", language
        except (
            httpx.HTTPError,
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            EOFError,
            wave.Error,
        ):
            pass
    if language == "hi-IN":
        try:
            return local_hindi(line), "local-hindi", language
        except (ImportError, OSError, RuntimeError, ValueError):
            pass
    return spoken_wav(line, language), "device", language


@lru_cache(maxsize=1)
def whisper(folder):
    from faster_whisper import WhisperModel

    return WhisperModel(
        str(folder),
        device="cpu",
        compute_type="int8",
        cpu_threads=3,
        local_files_only=True,
    )


def transcribe(data, filename, mime, folder, local_only=False):
    key = None if local_only else sarvam_key()
    if key:
        try:
            response = httpx.post(
                "https://api.sarvam.ai/speech-to-text",
                headers={"api-subscription-key": key},
                files={"file": (filename, data, mime)},
                data={"model": "saaras:v3", "mode": "transcribe"},
                timeout=30,
            )
            response.raise_for_status()
            transcript = response.json().get("transcript", "").strip()
            if transcript:
                return {"text": transcript, "provider": "Sarvam"}
        except (ValueError, httpx.HTTPError):
            pass
    if not (folder / "model.bin").exists():
        raise ValueError(
            "Speech transcription is unavailable. Type a question or install the local Whisper model."
        )
    from faster_whisper.audio import decode_audio
    import av

    with av.open(BytesIO(data)) as media:
        if media.duration and media.duration > 35 * av.time_base:
            raise ValueError("Record up to 30 seconds.")
    audio = decode_audio(BytesIO(data))
    if len(audio) > 35 * 16000:
        raise ValueError("Record up to 30 seconds.")
    segments, _ = whisper(folder).transcribe(audio, beam_size=1, vad_filter=True)
    return {
        "text": " ".join(s.text.strip() for s in segments).strip(),
        "provider": "Local Whisper",
    }
