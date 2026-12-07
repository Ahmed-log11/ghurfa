# backend/Dockerfile
# Owner: Ahmed
# Purpose: container for the FastAPI backend and LangGraph agents.
# Build context is the repo root (see docker-compose.yml): imports are `backend.*`
# and the mock store reads data/rooms/.
# Deploy notes: docs/DEPLOY.md

FROM python:3.11-slim

# HF_HOME: CLIP weights live inside the image (downloaded below), not fetched on the first request.
# GHURFA_UPLOADS_DIR: uploaded room photos. On a host with a volume, mount it at this path.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.cache/huggingface \
    GHURFA_UPLOADS_DIR=/app/data/uploads \
    GHURFA_RENDERS_DIR=/app/data/uploads/renders

WORKDIR /app

# OpenCV (pulled in by ultralytics for YOLO) needs these system libraries on a slim image.
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt backend/requirements-ml.txt backend/
# CPU-only torch FIRST (CLIP + YOLO): installed after ultralytics, pip would pull the CUDA build (GBs).
RUN pip install -r backend/requirements-ml.txt --extra-index-url https://download.pytorch.org/whl/cpu
RUN pip install -r backend/requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
# Bake the CLIP model into the image (~600 MB) so a cold start or restart does not re-download it.
# Must match CLIP_MODEL_ID in ml/taste/style_dna.py.
RUN python -c "from transformers import CLIPModel, CLIPProcessor; m='openai/clip-vit-base-patch32'; CLIPProcessor.from_pretrained(m); CLIPModel.from_pretrained(m)"

COPY backend/ backend/
COPY data/ data/
COPY ml/ ml/
# Files made at run time all live on the volume mounted at $GHURFA_UPLOADS_DIR, so a redeploy
# keeps them: photos, renders (GHURFA_RENDERS_DIR) and the 3D models, whose folder is fixed in
# ml/vision/product_to_3d.py, so it is linked there. Losing the models would pay TRELLIS again.
RUN mkdir -p "$GHURFA_UPLOADS_DIR" \
    && rm -rf /app/data/catalog/models \
    && ln -s "$GHURFA_UPLOADS_DIR/models" /app/data/catalog/models

EXPOSE 8000
# Hosts (Railway, Cloud Run, Render) pass the port in $PORT; locally it is 8000.
# One worker on purpose: taste sessions, Coordinator history and pending changes are kept in
# process memory (docs/DEPLOY.md, "Known issues"), so a second worker would not see them.
CMD ["sh", "-c", "mkdir -p \"$GHURFA_UPLOADS_DIR/models\" \"$GHURFA_RENDERS_DIR\" && exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips '*'"]
