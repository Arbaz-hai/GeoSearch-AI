from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import uvicorn
from app.settings import load_settings


def print_banner(settings, host: str, port: int) -> None:
    base_url = f"http://[{host}]:{port}" if ":" in host else f"http://{host}:{port}"
    db_stats = settings.database_path
    print("=" * 70)
    print("      GeoSearch | Imagery workspace")
    print("=" * 70)
    print(f"  Mode           : LOCAL (runtime model downloads disabled)")
    print(f"  Local SQLite   : {db_stats}")
    print(f"  Qdrant Path    : {settings.qdrant_path}")
    print(f"  Model Staging  : {settings.model_dir}")
    
    print("  Image chat     : CLIP region search and local Ollama")
    print("  Region index   :", settings.index_dir / "region-v1")
    
    print(f"\n  Web Interface  : {base_url}")
    print(f"  REST API Docs  : {base_url}/api/docs")
    print(f"  Health Check   : {base_url}/api/health")
    print("=" * 70)
    print("  Starting server...\n")


def main() -> None:
    settings = load_settings()
    port = int(os.environ.get("PORT", 7860))
    host = os.environ.get("HOST", "127.0.0.1")
    print_banner(settings, host, port)

    uvicorn.run(
        "app.main:app",
        host=host,
        port=port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
