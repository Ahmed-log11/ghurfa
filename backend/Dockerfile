# backend/Dockerfile
# Owner: Ahmed
# Purpose: container for the FastAPI backend and LangGraph agents.
# Build context is the repo root (see docker-compose.yml): imports are `backend.*`
# and the mock store reads data/rooms/.

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY backend/requirements.txt backend/requirements-ml.txt backend/
RUN pip install -r backend/requirements.txt
# CLIP on CPU (large layer, cached between builds)
RUN pip install -r backend/requirements-ml.txt --extra-index-url https://download.pytorch.org/whl/cpu

COPY backend/ backend/
COPY data/ data/
COPY ml/ ml/

EXPOSE 8000
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
