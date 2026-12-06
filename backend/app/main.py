"""
main.py

Owner: Ahmed
Purpose: FastAPI app entry point; mounts all routers under /api.

Run locally:  uvicorn backend.app.main:app --reload   (from the repo root)
Docs:         http://localhost:8000/docs

CORS: the browser app may call the API from the origins in FRONTEND_ORIGINS
(comma-separated, default http://localhost:3000), plus any origin matching the regex in
FRONTEND_ORIGIN_REGEX (unset = none), e.g. Vercel preview deploys.

Mounted: Ahmed's routers and shopping (Shaden). Person 2/4: add your router here once
your route file defines `router` (photos, design, shopping).
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Local runs: read the project's .env once, before the app's modules are imported. A real environment
# variable (Docker, Railway) always wins (override=False). Tests: conftest.py removes the keys.
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
except ImportError:
    pass

from backend.app.errors import register_error_handlers
from backend.app.store import check_config
from backend.app.routes import assist, auth, design, models3d, photos, rooms, shopping, taste

check_config()  # production without DATABASE_URL: fail the deploy, not the data
app = FastAPI(title="Ghurfa API", version="0.1.0")
register_error_handlers(app)


def _frontend_origins() -> list[str]:
    raw = os.getenv("FRONTEND_ORIGINS", "http://localhost:3000")
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


app.add_middleware(
    CORSMiddleware,
    allow_origins=_frontend_origins(),
    allow_origin_regex=os.getenv("FRONTEND_ORIGIN_REGEX") or None,
    allow_credentials=False,  # the token travels in the Authorization header, not in cookies
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

API_PREFIX = "/api"
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(rooms.router, prefix=API_PREFIX)
app.include_router(taste.router, prefix=API_PREFIX)
app.include_router(photos.router, prefix=API_PREFIX)
app.include_router(models3d.router, prefix=API_PREFIX)
app.include_router(assist.router, prefix=API_PREFIX)
app.include_router(shopping.router, prefix=API_PREFIX)
app.include_router(design.router, prefix=API_PREFIX)


@app.get(f"{API_PREFIX}/health", tags=["meta"])
def health() -> dict[str, str]:
    return {"status": "ok"}
