"""
taste.py

Owner: Ahmed
Purpose: POST /rooms/{id}/taste/palette, /taste/inspiration, /taste/pick, /taste/shades, /taste/suggest;
GET /rooms/{id}/taste.
Writes (Room state): style_dna

Logic lives in backend/tools/taste.py (palette, combining) and ml/taste/style_dna.py
(CLIP + vision model). The vision model and CLIP come in through Depends, so tests
override them with fakes. Pick is still a mock.
Shades and suggest write nothing: shades are colour maths, suggest asks the palette agent
(backend/nodes/palette_agent.py, Claude or its rules) for 3 palettes; the user's pick is then saved
with /taste/palette.
Uploaded images are data, never instructions.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.concurrency import run_in_threadpool

from backend.app import store
from backend.app.errors import ApiError
from backend.app.routes.auth import current_user
from backend.nodes import palette_agent
from backend.schemas.api import (
    ErrorResponse,
    InspirationResponse,
    PaletteRequest,
    PickRequest,
    ShadesRequest,
    ShadesResponse,
    SuggestedPalette,
    SuggestRequest,
    SuggestResponse,
    User,
)
from backend.schemas.room import StyleDNA
from backend.tools import palette_tools, taste
from backend.tools.registry import ToolInputError
from ml.taste.style_dna import InvalidImage, get_clip, get_vision_model, prepare_image

router = APIRouter(prefix="/rooms/{room_id}/taste", tags=["taste"])

MAX_IMAGES = 10
MAX_IMAGE_BYTES = 10 * 1024 * 1024

_ERRORS = {401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}


def vision_model_dep():
    """LangChain chat model that reads images, or None. Tests override this."""
    return get_vision_model()


def embedder_dep():
    """CLIP embedder (lazy, CPU). Tests override this."""
    return get_clip()


def palette_agent_dep():
    """The palette agent (Claude), or None: the rules suggest then. Tests override this."""
    return palette_agent.get_llm()


def _room(room_id: str, user: User):
    """The room, or 404 unless it belongs to the signed-in user."""
    return store.get_room_for_user(room_id, user.id)


def _current_dna(room_id: str, user: User) -> StyleDNA:
    return _room(room_id, user).style_dna or StyleDNA()


def _save_dna(room_id: str, user: User, dna: StyleDNA) -> StyleDNA:
    room = _room(room_id, user)
    saved = store.save_room(room.model_copy(update={"style_dna": dna}))
    return saved.style_dna


@router.post("/palette", response_model=StyleDNA, responses=_ERRORS)
def save_palette(
    room_id: str, body: PaletteRequest, user: User = Depends(current_user)
) -> StyleDNA:
    current = _room(room_id, user).style_dna
    try:
        dna = taste.set_palette(room_id, current, body)
    except ToolInputError:
        raise ApiError(422, "invalid_request", f"Unknown preset_id {body.preset_id!r}") from None
    return _save_dna(room_id, user, dna)


@router.post("/inspiration", response_model=InspirationResponse, responses=_ERRORS)
async def upload_inspiration(
    room_id: str,
    images: list[UploadFile] = File(...),
    vision_llm=Depends(vision_model_dep),
    embedder=Depends(embedder_dep),
    user: User = Depends(current_user),
) -> InspirationResponse:
    current = _room(room_id, user).style_dna  # 404 before reading any bytes
    if len(images) > MAX_IMAGES:
        raise ApiError(422, "invalid_image", f"Send at most {MAX_IMAGES} images")

    prepared: list[bytes] = []
    for img in images:
        if not (img.content_type or "").startswith("image/"):
            raise ApiError(422, "invalid_image", f"{img.filename} is not an image")
        data = await img.read()
        if len(data) > MAX_IMAGE_BYTES:
            raise ApiError(422, "invalid_image", f"{img.filename} is larger than 10 MB")
        try:
            prepared.append(prepare_image(data))
        except InvalidImage:
            raise ApiError(422, "invalid_image", f"{img.filename} is not a readable image") from None

    # CLIP + one vision call per image: blocking, so off the event loop.
    image_ids, dna = await run_in_threadpool(
        taste.add_inspiration, room_id, current, prepared, vision_llm, embedder
    )
    return InspirationResponse(image_ids=image_ids, style_dna=_save_dna(room_id, user, dna))


@router.post("/pick", response_model=StyleDNA, responses=_ERRORS)
def taste_pick(
    room_id: str, body: PickRequest, user: User = Depends(current_user)
) -> StyleDNA:
    # MOCK: the pick is accepted but does not change the Style DNA yet.
    return _current_dna(room_id, user)


@router.post("/shades", response_model=ShadesResponse, responses=_ERRORS)
def taste_shades(room_id: str, body: ShadesRequest, user: User = Depends(current_user)) -> ShadesResponse:
    _room(room_id, user)
    return ShadesResponse(shades=palette_tools.shades(body.color))


@router.post("/suggest", response_model=SuggestResponse, responses=_ERRORS)
async def taste_suggest(
    room_id: str,
    body: SuggestRequest,
    llm=Depends(palette_agent_dep),
    user: User = Depends(current_user),
) -> SuggestResponse:
    room = _room(room_id, user)
    # Claude can take a few seconds: off the event loop.
    palettes, used_llm = await run_in_threadpool(
        palette_agent.suggest_palettes, body.color, room.room.type, body.lang, llm
    )
    return SuggestResponse(
        palettes=[SuggestedPalette(**p.model_dump()) for p in palettes],
        source="agent" if used_llm else "rules",
    )


@router.get("", response_model=StyleDNA | None, responses=_ERRORS)
def get_taste(room_id: str, user: User = Depends(current_user)) -> StyleDNA | None:
    return _room(room_id, user).style_dna
