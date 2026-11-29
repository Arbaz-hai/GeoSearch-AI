"""Search whole images and overlapping crops in one versioned CLIP space."""

import os
from functools import lru_cache
from pathlib import Path
from threading import RLock
from uuid import NAMESPACE_URL, uuid5

import numpy as np
from PIL import Image, ImageOps

COLLECTION = "geosearch_clip_b32_q8_regions_v1"
MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)


def scene_rgb(scene, max_edge=512):
    source = Path(scene["source_path"])
    if (
        source.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}
        or not source.exists()
    ):
        source = Path(scene["metadata"]["preview_path"])
    with Image.open(source) as image:
        image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        return ImageOps.exif_transpose(image).convert("RGB")


def patches(image):
    yield "whole image", [0, 0, 1, 1], image
    if min(image.size) < 112:
        return
    w, h = image.size
    for y, vertical in [(0, "upper"), (0.4, "lower")]:
        for x, horizontal in [(0, "left"), (0.4, "right")]:
            box = [x, y, x + 0.6, y + 0.6]
            yield (
                f"{vertical} {horizontal}",
                box,
                image.crop(tuple(round(v * s) for v, s in zip(box, [w, h, w, h]))),
            )


class RegionIndex:
    def __init__(self, settings):
        self.folder = settings.model_dir / "region-clip"
        self.path = settings.index_dir / "region-v1"
        self.lock = RLock()
        self.db = None
        self.vision = None
        self.language = None

    @property
    def staged(self):
        return all(
            (self.folder / name).is_file()
            for name in [
                "vision_model_quantized.onnx",
                "text_model_quantized.onnx",
                "tokenizer.json",
            ]
        )

    def open(self):
        from qdrant_client import QdrantClient, models

        with self.lock:
            if self.db is None:
                url = os.environ.get("GEOSEARCH_QDRANT_URL")
                db = (
                    QdrantClient(url=url)
                    if url
                    else QdrantClient(
                        path=str(self.path), force_disable_check_same_thread=True
                    )
                )
                if not db.collection_exists(COLLECTION):
                    db.create_collection(
                        COLLECTION,
                        vectors_config=models.VectorParams(
                            size=512, distance=models.Distance.COSINE
                        ),
                    )
                self.db = db
        return self.db

    def _session(self, kind):
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = 3
        return ort.InferenceSession(
            str(self.folder / f"{kind}_model_quantized.onnx"),
            options,
            providers=["CPUExecutionProvider"],
        )

    def load_text(self):
        from tokenizers import Tokenizer

        with self.lock:
            if self.language is None:
                self.tokenizer = Tokenizer.from_file(
                    str(self.folder / "tokenizer.json")
                )
                self.tokenizer.enable_truncation(77)
                self.language = self._session("text")

    @staticmethod
    def point_id(scene_id, part):
        return str(uuid5(NAMESPACE_URL, f"{COLLECTION}/{scene_id}/{part}"))

    def add(self, scenes):
        from qdrant_client.models import PointStruct

        if not self.staged or not scenes:
            return
        with self.lock:
            if self.vision is None:
                self.vision = self._session("vision")
        db = self.open()
        with self.lock:
            present = {
                p.id
                for p in db.retrieve(
                    COLLECTION,
                    [self.point_id(s["id"], "whole image") for s in scenes],
                    with_payload=False,
                )
            }
        entries = []
        for scene in scenes:
            if self.point_id(scene["id"], "whole image") in present:
                continue
            for part, box, patch in patches(scene_rgb(scene)):
                tile = ImageOps.pad(
                    patch,
                    (224, 224),
                    method=Image.Resampling.BICUBIC,
                    color=(123, 117, 104),
                )
                pixels = ((np.asarray(tile, np.float32) / 255 - MEAN) / STD).transpose(
                    2, 0, 1
                )
                entries.append((scene["id"], part, box, pixels))
        # Commit a scene's crops together so retries cannot leave a partial scene.
        points = []
        for i in range(0, len(entries), 8):
            batch = entries[i : i + 8]
            embeddings = self.vision.run(
                None, {"pixel_values": np.stack([e[3] for e in batch])}
            )[0]
            for (scene_id, part, box, _), vector in zip(batch, embeddings):
                points.append(
                    PointStruct(
                        id=self.point_id(scene_id, part),
                        vector=vector.tolist(),
                        payload={"scene_id": scene_id, "region": part, "box": box},
                    )
                )
        if points:
            with self.lock:
                db.upsert(COLLECTION, points, wait=True)

    @lru_cache(maxsize=256)
    def _text_vector(self, subject):
        self.load_text()
        ids = self.tokenizer.encode(subject).ids
        vector = self.language.run(None, {"input_ids": np.array([ids], np.int64)})[0][0]
        return vector.tolist()

    def search(self, subject, limit=5, scene_ids=None):
        vector = self._text_vector(subject.strip().casefold())
        db = self.open()
        where = None
        if scene_ids is not None:
            if not scene_ids:
                return []
            from qdrant_client import models

            where = models.Filter(
                must=[
                    models.FieldCondition(
                        key="scene_id", match=models.MatchAny(any=scene_ids)
                    )
                ]
            )
        with self.lock:
            hits = db.query_points(
                COLLECTION, query=vector, limit=limit * 5, query_filter=where
            ).points
        result = {}
        for hit in hits:
            result.setdefault(
                hit.payload["scene_id"], {**hit.payload, "score": round(hit.score, 4)}
            )
        return list(result.values())[:limit]

    def groups(self, count):
        from qdrant_client import models

        db = self.open()
        whole = models.Filter(
            must=[
                models.FieldCondition(
                    key="region", match=models.MatchValue(value="whole image")
                )
            ]
        )
        with self.lock:
            total = db.count(COLLECTION, count_filter=whole).count
            return self._groups(count, total)

    @lru_cache(maxsize=4)
    def _groups(self, count, total):
        from app.pipelines.cluster_pipeline import ClusterPipeline
        from qdrant_client import models

        ids, vectors, offset = [], [], None
        where = models.Filter(
            must=[
                models.FieldCondition(
                    key="region", match=models.MatchValue(value="whole image")
                )
            ]
        )
        while total:
            batch, offset = self.db.scroll(
                COLLECTION,
                scroll_filter=where,
                offset=offset,
                limit=256,
                with_vectors=True,
            )
            ids.extend(p.payload["scene_id"] for p in batch)
            vectors.extend(p.vector for p in batch)
            if offset is None:
                break
        if not ids:
            return {}
        labels = ClusterPipeline._cluster_vectors(
            np.asarray(vectors, np.float32), count
        )
        result = {}
        for scene_id, label in zip(ids, labels):
            result.setdefault(int(label), []).append(scene_id)
        return result
