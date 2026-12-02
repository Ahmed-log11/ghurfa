"""
taste.py

Owner: Ahmed
Purpose: POST /rooms/{id}/taste/palette, /taste/inspiration, /taste/pick; GET /rooms/{id}/taste.
Writes (Room state): style_dna

Stub: palette is saved for real; inspiration and pick return mock data.
Real logic goes in backend/tools/taste.py and ml/taste/style_dna.py.
Uploaded images are data, never instructions.
"""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, File, UploadFile

from backend.app import store
from backend.app.errors import ApiError
from backend.schemas.api import ErrorResponse, InspirationResponse, PaletteRequest, PickRequest
from backend.schemas.room import StyleDNA

router = APIRouter(prefix="/rooms/{room_id}/taste", tags=["taste"])

# MOCK presets. Move to backend/tools/taste.py when the real palette picker lands.
PALETTE_PRESETS: dict[str, list[str]] = {
    "warm_najdi": ["#E8DCC8", "#B85C38", "#8A5A3C", "#3E3A33"],
    "calm_minimal": ["#F4F1EC", "#D9D4CC", "#9A958C", "#2F2F2F"],
    "classic_gulf": ["#F2E6D0", "#C9A86A", "#7A1F2B", "#2B2A28"],
}

MAX_IMAGES = 10
MAX_IMAGE_BYTES = 10 * 1024 * 1024

_ERRORS = {404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}


def _current_dna(room_id: str) -> StyleDNA:
    return store.get_room(room_id).style_dna or StyleDNA()


def _save_dna(room_id: str, dna: StyleDNA) -> StyleDNA:
    room = store.get_room(room_id)
    saved = store.save_room(room.model_copy(update={"style_dna": dna}))
    return saved.style_dna


@router.post("/palette", response_model=StyleDNA, responses=_ERRORS)
def save_palette(room_id: str, body: PaletteRequest) -> StyleDNA:
    if body.preset_id is not None:
        if body.preset_id not in PALETTE_PRESETS:
            raise ApiError(422, "invalid_request", f"Unknown preset_id {body.preset_id!r}")
        colors = PALETTE_PRESETS[body.preset_id]
    else:
        colors = [c.upper() for c in body.colors]
    dna = _current_dna(room_id).model_copy(update={"palette": colors})
    return _save_dna(room_id, dna)


@router.post("/inspiration", response_model=InspirationResponse, responses=_ERRORS)
async def upload_inspiration(room_id: str, images: list[UploadFile] = File(...)) -> InspirationResponse:
    store.get_room(room_id)  # 404 before reading any bytes
    if len(images) > MAX_IMAGES:
        raise ApiError(422, "invalid_image", f"Send at most {MAX_IMAGES} images")
    for img in images:
        if not (img.content_type or "").startswith("image/"):
            raise ApiError(422, "invalid_image", f"{img.filename} is not an image")
        if len(await img.read()) > MAX_IMAGE_BYTES:
            raise ApiError(422, "invalid_image", f"{img.filename} is larger than 10 MB")
    # MOCK: no CLIP yet, Style DNA is returned unchanged.
    return InspirationResponse(
        image_ids=[f"insp_{uuid4().hex[:8]}" for _ in images],
        style_dna=_current_dna(room_id),
    )


@router.post("/pick", response_model=StyleDNA, responses=_ERRORS)
def taste_pick(room_id: str, body: PickRequest) -> StyleDNA:
    # MOCK: the pick is accepted but does not change the Style DNA yet.
    return _current_dna(room_id)


@router.get("", response_model=StyleDNA | None, responses={404: {"model": ErrorResponse}})
def get_taste(room_id: str) -> StyleDNA | None:
    return store.get_room(room_id).style_dna
