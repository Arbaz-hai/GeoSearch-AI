"""Optional persistent cosine index; the application uses QdrantStore for retrievals."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import numpy as np


class FaissStore:
    COLLECTIONS = ("visual", "temporal", "sar_optical")

    def __init__(self, index_dir: str | Path, dimension: int = 512):
        self.index_dir = Path(index_dir)
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.dimension = dimension
        self.lock = threading.RLock()
        self.path = self.index_dir / "records.json"
        self.records = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.backend = "numpy-exact-cosine"

    def upsert(self, collection: str, point_id: str, vector: np.ndarray,
               payload: dict[str, Any] | None = None) -> bool:
        values = np.asarray(vector, dtype=np.float32).reshape(-1)
        if values.size != self.dimension:
            raise ValueError(f"Expected {self.dimension} dimensions, got {values.size}")
        values = values / max(float(np.linalg.norm(values)), 1e-12)
        with self.lock:
            self.records.setdefault(collection, {})[point_id] = {
                "vector": values.tolist(), "payload": payload or {},
            }
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps(self.records), encoding="utf-8")
            temporary.replace(self.path)
        return True

    def search(self, collection: str, vector: np.ndarray, limit: int = 20) -> list[dict]:
        values = np.asarray(vector, dtype=np.float32).reshape(-1)
        if values.size != self.dimension:
            raise ValueError("Query dimension does not match index")
        values /= max(float(np.linalg.norm(values)), 1e-12)
        with self.lock:
            results = [{"id": key, "score": float(np.dot(values, record["vector"])),
                        "payload": record["payload"]}
                       for key, record in self.records.get(collection, {}).items()]
        return sorted(results, key=lambda item: item["score"], reverse=True)[:limit]

    def stats(self) -> dict:
        return {"backend": self.backend, "collections": {
            name: len(self.records.get(name, {})) for name in self.COLLECTIONS}}
