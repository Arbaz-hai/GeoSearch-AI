"""Download pinned local inference weights. Runtime inference stays offline."""

import hashlib
import json
import shutil
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1] / "data" / "models"
PACKAGES = [
    (
        "rhasspy/piper-voices",
        "5ec43b186ef915a195d3ddbcfd9916e76c503c3f",
        "hindi-voice",
        [
            "hi/hi_IN/priyamvada/medium/" + name
            for name in (
                "hi_IN-priyamvada-medium.onnx",
                "hi_IN-priyamvada-medium.onnx.json",
                "MODEL_CARD",
            )
        ],
    ),
    (
        "Xenova/clip-vit-base-patch32",
        "6b7c523703ae26e39be4b03774966f8571c7f523",
        "region-clip",
        [
            "onnx/vision_model_quantized.onnx",
            "onnx/text_model_quantized.onnx",
            "tokenizer.json",
        ],
    ),
    (
        "Systran/faster-whisper-tiny",
        "d90ca5fe260221311c53c58e660288d3deb8d356",
        "whisper-tiny",
        ["model.bin", "config.json", "tokenizer.json", "vocabulary.txt"],
    ),
]


def fetch(task):
    url, target, size, digest = task
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size == size:
        with target.open("rb") as stream:
            if (
                not digest
                or hashlib.file_digest(stream, "sha256").hexdigest() == digest
            ):
                return
    part = target.with_suffix(".part")
    with urlopen(url, timeout=120) as response, part.open("wb") as stream:
        shutil.copyfileobj(response, stream, 1024 * 1024)
    with part.open("rb") as stream:
        if (
            part.stat().st_size != size
            or digest
            and hashlib.file_digest(stream, "sha256").hexdigest() != digest
        ):
            raise ValueError(f"Incomplete model file: {target.name}")
    part.replace(target)
    print(target.name, flush=True)


def stage_hindi_translation():
    archive = ROOT.parent / "downloads" / "translate-en_hi-1_1.argosmodel"
    fetch(
        (
            "https://argos-net.com/v1/translate-en_hi-1_1.argosmodel",
            archive,
            106752178,
            "60470a003a9c7339db8c060ed8eafc7cf999ba90dfa5dceebd8d0a4f75f1d3f0",
        )
    )
    with zipfile.ZipFile(archive) as package:
        for name in (
            "model/model.bin",
            "model/shared_vocabulary.txt",
            "sentencepiece.model",
            "metadata.json",
            "README.md",
        ):
            target = ROOT / "en-hi" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_suffix(".part")
            with package.open("en_hi/" + name) as src, part.open("wb") as out:
                shutil.copyfileobj(src, out)
            part.replace(target)


if __name__ == "__main__":
    tasks = []
    for repo, rev, folder, names in PACKAGES:
        with urlopen(
            f"https://huggingface.co/api/models/{repo}/revision/{rev}?blobs=true"
        ) as response:
            files = {f["rfilename"]: f for f in json.load(response)["siblings"]}
        for name in names:
            info = files[name]
            tasks.append(
                (
                    f"https://huggingface.co/{repo}/resolve/{rev}/{name}?download=true",
                    ROOT / folder / Path(name).name,
                    info["size"],
                    info.get("lfs", {}).get("sha256"),
                )
            )
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(fetch, tasks))
    stage_hindi_translation()
