FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    GEOSEARCH_PUBLIC_READ_ONLY=true \
    SAT_CHANGE_OFFLINE=true \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

COPY requirements-core.txt .
RUN pip install --no-cache-dir -r requirements-core.txt

COPY app ./app
COPY config ./config
COPY scripts/stage_eurosat.py ./scripts/stage_eurosat.py
COPY scripts/start_public_demo.sh ./scripts/start_public_demo.sh

CMD ["sh", "scripts/start_public_demo.sh"]
