"""Stage the local coverage models and a paired sample from the official LEVIR-CD+ test split."""
import argparse
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.settings import load_settings

LEVIR_REV = "6a0e4b0e9cc0057a913132fa2963a192755259d6"
DATASET_SOURCE = "https://github.com/S2Looking/Dataset"
PAIR_BLOBS = {
    638: {'A': '69ff6d104bc742ea4f7f04a4c5d782224de76be2', 'B': 'cc07a6081ce71a3d947ae53313619323bc9898ce', 'label': '04b1c624b2bea243105897979f1f03f123ffde1b'},
    639: {'A': 'df49a6ec87021b6deb24e95d9b67358bb7cd3932', 'B': '7932f621206978a73847ff5bc21363c458f40322', 'label': '4a9abe4bb9f37709dfe44dcae82ede92112df1b6'},
    640: {'A': 'a9a027a9dc831be573e023e7e8377fca1e9ccf99', 'B': '2405b5e58d439a16c161f0a37c1c5f636ff113ff', 'label': 'ab6e58792c3a59300399bd1736512a450e449b40'},
    641: {'A': '4b7a4e019c8fb9026a52bea5aa52d1c53d5ff643', 'B': '926e679f8e5e904859efee01a7771bc8b7ecdb60', 'label': 'b8a789a4fc887e41c58756e30d22cac2d3d4e8b6'},
    642: {'A': '14a652e62dda3e63ce4067e8fed2879fe950446d', 'B': '9f73fbf1cf48f787f266be3c5715131a1ba39f4e', 'label': '46479d61974208ad4728308dde50261821ecb362'},
    643: {'A': 'd546f95cdd3b9a09aa3dc319e8e3e67efe441fd5', 'B': '93e20c96993dac1387527b0259e3f02d2c4a8369', 'label': 'e4dfeb655ade4594abceb203e19447be28c0cda1'},
    644: {'A': '16960223f03ed53c669420fea574312c28cce877', 'B': 'fa48a2ea72a30b8c37f14ae572fd3afb5c8f113a', 'label': '02a1e34fa9875fefc208a788e433eb88a84f0009'},
    645: {'A': '7fff9011d48ede2e27f4f4bd997153c86fd6ce92', 'B': '44745ae857e2eeb53610d48e1fc682536e5003e7', 'label': '4ccb4b3fe49ff90d065cdc62609c09e9ca0c8499'},
}
MODEL_FILES = {
    "yolo.onnx": ("https://huggingface.co/mobilint/YOLOv8n-seg/resolve/c0a57c1c4851048fe39a0b0d6523e58c3b435953/yolov8n-seg.onnx",
                  "cb1e689c548b3fa019691c9c1762f38a76276981ce75d31f6c5aae396dbff78b"),
    "aerial.onnx": ("https://raw.githubusercontent.com/PUTvision/qgis-plugin-deepness/71d01437097dd6eba6f610a02077ed99261ae574/examples/deeplabv3_segmentation_landcover/deeplabv3_landcover_4c.onnx",
                    "3c82806dfe6a582ba26642427ef5533595981ec2bb6d4d3a3c4a3f06ac4753c4"),
    "street.onnx": ("https://huggingface.co/Xenova/segformer-b0-finetuned-ade-512-512/resolve/d3e5499fa8701ff0453ca940a8dfeae39b2f1504/onnx/model.onnx",
                    "3e5c18a4be395f16646438d54c42377ddc202edfa33d5eced0c9506de75c44c2"),
}

def read_url(url):
    with urlopen(Request(url, headers={"User-Agent": "GeoSearch"}), timeout=90) as response:
        return response.read()

def download(url, target, digest, git_blob=False):
    def checksum(data):
        if git_blob:
            return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        return hashlib.sha256(data).hexdigest()
    if target.is_file() and checksum(target.read_bytes()) == digest:
        return
    data = read_url(url)
    if checksum(data) != digest:
        raise ValueError(f"Checksum mismatch for {target.name}")
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    part.write_bytes(data)
    part.replace(target)

def stage(settings):
    folder = settings.raw_dir / "levir-plus"
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda name: download(MODEL_FILES[name][0], settings.model_dir / "area" / name,
                                             MODEL_FILES[name][1]), MODEL_FILES))
        def get_pair(number):
            for directory, period in [("label", "reference"), ("A", "before"), ("B", "after")]:
                member = f"LEVIR-CD+/LEVIR-CD+/test/{directory}/train_{number}.png"
                url = f"https://raw.githubusercontent.com/S2Looking/Dataset/{LEVIR_REV}/{member}"
                target = (settings.data_dir / "references" / "levir-plus" / f"{number}.png" if period == "reference"
                          else folder / f"LEVIR-{number}-{period}.png")
                download(url, target, PAIR_BLOBS[number][directory], git_blob=True)
                with Image.open(target) as image:
                    if image.size != (1024, 1024):
                        raise ValueError(f"Unexpected image dimensions in {member}")
                if period != "reference":
                    meta = {"dataset": "LEVIR-CD+", "title": f"Site {number} · {period.title()}", "category": "Paired aerial imagery",
                            "description": f"High-resolution overhead image of site {number}, {period} capture of a building-change pair.",
                            "semantic_tags": ["overhead", "building change study", "paired imagery", period],
                            "sensor": "High-resolution optical RGB", "resolution": "0.5 m/pixel", "bands": "RGB",
                            "source_url": DATASET_SOURCE, "license": "See the LEVIR dataset authors’ imagery terms.",
                            "skip_quality_mask": True, "acquisition_date": "", "temporal_eligible": False,
                            "pair_id": str(number), "period": period}
                    target.with_suffix(".geo.json").write_text(json.dumps({"metadata": meta}, ensure_ascii=False), encoding="utf-8")
        list(pool.map(get_pair, range(638, 646)))
    return folder

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", action="store_true", help="Queue a library import on the running local server")
    args = parser.parse_args()
    path = stage(load_settings())
    print("Verified 8 image pairs, 8 published masks and 3 inference models.")
    if args.index:
        import httpx
        response = httpx.post("http://127.0.0.1:7860/api/imports/path", json={"path": str(path)})
        response.raise_for_status()
        print("Import job", response.json()["id"])

