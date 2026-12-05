"""
main.py

Owner: Ahmed
Purpose: FastAPI app entry point; mounts all routers under /api.

Run locally:  uvicorn backend.app.main:app --reload   (from the repo root)
Docs:         http://localhost:8000/docs

Only Ahmed's routers are mounted for now. Person 2/3/4: add your router here once
your route file defines `router` (photos, design, shopping).
"""

from __future__ import annotations

from fastapi import FastAPI

from backend.app.errors import register_error_handlers
from backend.app.routes import assist, auth, models3d, photos, rooms, taste

app = FastAPI(title="Ghurfa API", version="0.1.0")
register_error_handlers(app)

API_PREFIX = "/api"
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(rooms.router, prefix=API_PREFIX)
app.include_router(taste.router, prefix=API_PREFIX)
app.include_router(photos.router, prefix=API_PREFIX)
app.include_router(models3d.router, prefix=API_PREFIX)
app.include_router(assist.router, prefix=API_PREFIX)


@app.get(f"{API_PREFIX}/health", tags=["meta"])
def health() -> dict[str, str]:
    return {"status": "ok"}
