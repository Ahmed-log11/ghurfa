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
    GHURFA_UPLOADS_DIR=/app/data/uploads

WORKDIR /app

COPY backend/requirements.txt backend/requirements-ml.txt backend/
RUN pip install -r backend/requirements.txt
# CLIP on CPU (large layer, cached between builds)
RUN pip install -r backend/requirements-ml.txt --extra-index-url https://download.pytorch.org/whl/cpu
# Bake the CLIP model into the image (~600 MB) so a cold start or restart does not re-download it.
# Must match CLIP_MODEL_ID in ml/taste/style_dna.py.
RUN python -c "from transformers import CLIPModel, CLIPProcessor; m='openai/clip-vit-base-patch32'; CLIPProcessor.from_pretrained(m); CLIPModel.from_pretrained(m)"

COPY backend/ backend/
COPY data/ data/
COPY ml/ ml/
RUN mkdir -p "$GHURFA_UPLOADS_DIR"

EXPOSE 8000
# Hosts (Railway, Cloud Run, Render) pass the port in $PORT; locally it is 8000.
# One worker on purpose: taste sessions, Coordinator history and pending changes are kept in
# process memory (docs/DEPLOY.md, "Known issues"), so a second worker would not see them.
CMD ["sh", "-c", "exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips '*'"]
