"""
models3d.py

Owner: Person 2 (Vision)
Purpose: 3D models of catalog products for screen 6.

GET  /products/{id}/model   The product's .glb file. Free and public, so <model-viewer> or three.js can
                            load it by URL. If there is no file yet, a stand-in box (real size, product
                            photo on the front) is made on the spot. Header X-Model-Kind: trellis | box.
POST /products/{id}/model   Signed-in only. Starts a real 3D model with TRELLIS.2 in the background
                            (costs about $0.25 per product, once). The next GET returns it when ready.

Making a real model costs money, so only signed-in users can start one, each product is tried at most
once, and a product that is already being made is not started twice.
"""

from __future__ import annotations

import os
import threading

from fastapi import APIRouter, BackgroundTasks, Depends
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend.app.errors import ApiError
from backend.app.routes.auth import current_user
from backend.schemas.api import ErrorResponse, User
from ml.vision import product_to_3d as p3d

router = APIRouter(prefix="/products/{product_id}", tags=["3d models"])

_in_progress: set[str] = set()        # products being made right now
_lock = threading.Lock()


class ModelStatus(BaseModel):
    product_id: str
    kind: str | None          # "trellis", "box", or None if nothing was made yet
    upgrading: bool           # True while a real model is being made


def _row(product_id: str) -> dict:
    row = p3d.load_catalog().get(product_id)
    if row is None:
        raise ApiError(404, "invalid_request", f"No product with id {product_id!r}")
    return row


def _upgrade(row: dict) -> None:
    try:
        p3d.upgrade_to_trellis(row)
    finally:
        with _lock:
            _in_progress.discard(row["product_id"])


@router.get(
    "/model",
    response_class=FileResponse,
    responses={200: {"content": {"model/gltf-binary": {}}}, 404: {"model": ErrorResponse}},
)
async def get_model(product_id: str) -> FileResponse:
    row = _row(product_id)
    # this returns the file we have, or makes the free box (never calls TRELLIS)
    path, kind = await run_in_threadpool(p3d.model_for, row, False)
    return FileResponse(path, media_type="model/gltf-binary", filename=f"{product_id}.glb",
                        headers={"X-Model-Kind": kind})


@router.post("/model", response_model=ModelStatus,
             responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}})
def start_model(product_id: str, tasks: BackgroundTasks, user: User = Depends(current_user)) -> ModelStatus:
    row = _row(product_id)
    start = bool(os.environ.get("FAL_KEY")) and p3d.worth_trying_trellis(product_id)
    with _lock:
        if start and product_id not in _in_progress:
            _in_progress.add(product_id)
            tasks.add_task(_upgrade, row)
        upgrading = product_id in _in_progress
    return ModelStatus(product_id=product_id, kind=p3d.model_kind(product_id), upgrading=upgrading)
