#!/bin/sh
set -eu

if [ "${GEOSEARCH_SEED_EUROSAT:-true}" = "true" ] && [ ! -f data/eurosat-manifest.json ]; then
    python scripts/stage_eurosat.py --per-class "${GEOSEARCH_DEMO_PER_CLASS:-20}"
fi

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-7860}"
