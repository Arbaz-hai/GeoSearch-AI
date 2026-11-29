"""Exclusive visible-pixel coverage on a common frame, using local ONNX masks."""
from collections import OrderedDict
from functools import lru_cache
from hashlib import blake2b
from pathlib import Path
from threading import RLock

import numpy as np
from PIL import Image, ImageOps

# IDs are shared by the image inspector, comparison masks and tabular results.
LABELS = ("Other", "Vegetation", "Buildings", "People", "Water", "Roads", "Uncertain")
COLORS = ("#929995", "#4b986d", "#cf8455", "#ba6094", "#568fbe", "#c2ae62", "#dce1df")
OTHER, VEGETATION, BUILDING, PERSON, WATER, ROAD, UNCERTAIN = range(len(LABELS))
PALETTE = np.array([tuple(bytes.fromhex(color[1:])) for color in COLORS], dtype=np.uint8)
MEAN = np.array([.485, .456, .406], np.float32)
STD = np.array([.229, .224, .225], np.float32)
AERIAL_CLASSES = np.array([OTHER, BUILDING, VEGETATION, WATER, ROAD], np.uint8)
STREET_CLASSES = np.full(150, OTHER, np.uint8)
for group, indices in [(VEGETATION, [4, 9, 17, 66, 72]), (BUILDING, [1, 25, 48, 79]),
                       (WATER, [21, 26, 60, 128, 113]), (ROAD, [6]), (UNCERTAIN, [12])]:
    STREET_CLASSES[indices] = group

def letterbox(image, edge):
    resized = ImageOps.contain(image, (edge, edge), Image.Resampling.BILINEAR)
    x, y = (edge - resized.width) // 2, (edge - resized.height) // 2
    canvas = Image.new("RGB", (edge, edge), (114, 114, 114))
    canvas.paste(resized, (x, y))
    return np.asarray(canvas, np.float32) / 255, (x, y, x + resized.width, y + resized.height)

def tensor(rgb):
    return np.ascontiguousarray(rgb.transpose(2, 0, 1)[None])

def restore(mask, edge, crop, size):
    image = Image.fromarray(mask).resize((edge, edge), Image.Resampling.NEAREST).crop(crop)
    return np.asarray(image.resize(size, Image.Resampling.NEAREST))

def people_mask(session, image):
    rgb, crop = letterbox(image, 640)
    detection, proto = session.run(None, {session.get_inputs()[0].name: tensor(rgb)})
    rows = detection[0].T
    # COCO person is class 0. Boxes only clip the learned instance masks.
    candidates = rows[(rows[:, 4] >= .4) & (rows[:, 4:84].argmax(1) == 0)]
    canvas = np.zeros((640, 640), np.uint8)
    if len(candidates):
        pending = candidates[np.argsort(-candidates[:, 4])[:300]]
        centers, sizes = pending[:, :2], pending[:, 2:4]
        boxes = np.concatenate([centers - sizes / 2, centers + sizes / 2], axis=1).clip(0, 640)
        areas = np.prod(boxes[:, 2:] - boxes[:, :2], axis=1)
        order = np.arange(len(pending))
        while len(order):
            i = order[0]
            x1, y1 = np.floor(boxes[i, :2]).astype(int)
            x2, y2 = np.ceil(boxes[i, 2:]).astype(int)
            if x2 > x1 and y2 > y1:
                logits = (pending[i, 84:] @ proto[0].reshape(32, -1)).reshape(proto.shape[-2:])
                full = np.asarray(Image.fromarray(logits).resize((640, 640), Image.Resampling.BILINEAR))
                canvas[y1:y2, x1:x2] |= full[y1:y2, x1:x2] > 0
            rest = order[1:]
            overlap = np.maximum(0, np.minimum(boxes[i, 2:], boxes[rest, 2:]) -
                                 np.maximum(boxes[i, :2], boxes[rest, :2])).prod(axis=1)
            order = rest[overlap / np.maximum(areas[i] + areas[rest] - overlap, 1) < .5]
    return restore(canvas, 640, crop, image.size).astype(bool)

def terrain_mask(session, image, view):
    rgb, crop = letterbox(image, 512)
    if view == "street":
        rgb = (rgb - MEAN) / STD
    values = session.run(None, {session.get_inputs()[0].name: tensor(rgb)})[0][0]
    if view == "street":
        # Logits from SegFormer, in ADE20K label order.
        values -= values.max(axis=0)
        np.exp(values, out=values)
        values /= values.sum(axis=0)
    lookup = AERIAL_CLASSES if view == "aerial" else STREET_CLASSES
    mask = lookup[values.argmax(axis=0)]
    mask[values.max(axis=0) < .45] = UNCERTAIN
    return restore(mask, 512, crop, image.size).copy()

def strips(length):
    if length <= 512:
        return [(0, length, 0, length)]
    # Centre the join inside the overlap. A small trailing sliver never gets
    # enlarged to a full tile. Inputs are bounded to 1024 by the reader.
    end_start = length - 512
    seam = length // 2
    return [(0, 512, 0, seam), (end_start, length, seam, length)]


def classified_frame(session, image, view):
    if view != "aerial" or max(image.size) <= 576:
        return terrain_mask(session, image, view)
    mask = np.empty((image.height, image.width), np.uint8)
    for y0, y1, top, bottom in strips(image.height):
        for x0, x1, left, right in strips(image.width):
            tile = terrain_mask(session, image.crop((x0, y0, x1, y1)), view)
            mask[top:bottom, left:right] = tile[top-y0:bottom-y0, left-x0:right-x0]
    return mask


class CoverageEngine:
    def __init__(self, folder):
        self.folder = folder
        self.sessions = {}
        self.model_versions = {}
        self.cache = OrderedDict()
        self.lock = RLock()

    def session(self, name):
        import onnxruntime as rt
        if name not in self.sessions:
            opts = rt.SessionOptions()
            opts.intra_op_num_threads = 3
            self.sessions[name] = rt.InferenceSession(str(self.folder / (name + ".onnx")), opts,
                                                       providers=["CPUExecutionProvider"])
        return self.sessions[name]

    def mask(self, image, view):
        if view not in ("aerial", "street"):
            raise ValueError("Choose an aerial view or a street photo.")
        if min(image.size) < 96:
            return None, "Too few pixels to estimate class coverage reliably."
        sample = np.asarray(image.resize((64, 64)), dtype=np.float32)
        if np.max(np.percentile(sample, 98, axis=(0, 1)) - np.percentile(sample, 2, axis=(0, 1))) < 12:
            return None, "Too little contrast to distinguish classes reliably."
        key = view, image.size, blake2b(image.tobytes(), digest_size=16).digest()
        with self.lock:
            for name in (view, "yolo"):
                path = self.folder / (name + ".onnx")
                if not path.is_file():
                    return None, "Area models are unavailable. Stage them with scripts/stage_area.py."
                version = path.stat().st_mtime_ns
                if self.model_versions.get(name) != version:
                    if name in self.sessions:
                        self.sessions.pop(name)
                        self.cache.clear()
                    self.model_versions[name] = version
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key], None
            classes = classified_frame(self.session(view), image, view)
            classes[people_mask(self.session("yolo"), image)] = PERSON
            classes.flags.writeable = False
            self.cache[key] = classes
            if len(self.cache) > 48:
                self.cache.popitem(last=False)
            return classes, None

@lru_cache(maxsize=3)
def engine(model_dir):
    return CoverageEngine(model_dir / "area")

def shares(mask):
    return np.bincount(mask.ravel(), minlength=len(LABELS)) * (100 / mask.size)

def method_note(view):
    terrain = ("DeepLabV3+ estimates woodland, buildings, water and roads. The vegetation row covers woodland."
               if view == "aerial" else "SegFormer estimates visible buildings, plant cover, water and roads.")
    return terrain + " YOLOv8 measures visible person masks. Small or distant people can be missed."

def image_report(mask, view):
    return {"available": True, "method": method_note(view), "view": view,
            "rows": [{"label": LABELS[i], "color": COLORS[i], "pct": round(float(p), 2)}
                     for i, p in enumerate(shares(mask))]}


def scene_report(services, scene, view):
    from app.index.regions import scene_rgb

    model_dir = services.settings.model_dir
    source = Path(scene["source_path"])
    if source.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"} or not source.is_file():
        source = Path(scene["metadata"]["preview_path"])
    files = [source, model_dir / "area" / (view + ".onnx"), model_dir / "area/yolo.onnx"]
    signature = ["area-v1"]
    for path in files:
        if path.is_file():
            stat = path.stat()
            signature.extend((stat.st_size, stat.st_mtime_ns))
        else:
            signature.append(None)
    stored = scene["metadata"].get("area_coverage", {}).get(view, {})
    if stored.get("signature") == signature:
        return stored
    mask, reason = engine(model_dir).mask(scene_rgb(scene, 1024 if view == "aerial" else 512), view)
    if mask is None:
        return {"available": False, "reason": reason}
    report = {**image_report(mask, view), "signature": signature}
    services.metadata.save_area_coverage(scene["id"], view, report)
    return report

def pair_report(first, last, view):
    comparable = (first != UNCERTAIN) & (last != UNCERTAIN)
    changed = comparable & (first != last)
    a, b = shares(first), shares(last)
    rows = [{"label": LABELS[i], "color": COLORS[i], "before": round(float(a[i]), 2),
             "after": round(float(b[i]), 2), "delta": round(float(b[i] - a[i]), 2)} for i in range(len(LABELS))]
    building_changes = comparable & ((first == BUILDING) != (last == BUILDING))
    return {"available": True, "view": view, "method": method_note(view), "rows": rows,
            "building_changed_pct": round(float(building_changes.mean() * 100), 2),
            "class_changed_pct": round(float(changed.mean() * 100), 2),
            "comparable_pct": round(float(comparable.mean() * 100), 2)}, changed

