"""
photos.py

Owner: Person 2 (Vision)
Purpose: POST /rooms/{id}/photos, GET /rooms/{id}/photos/{photo_id}/image, GET /rooms/{id}/renders/{render_id}/image,
PATCH /rooms/{id}/photos/{photo_id}/corners,
PATCH /rooms/{id}/openings, POST /rooms/{id}/render.
Writes (Room state): photos, openings, renders

POST /photos   screen 1: the user uploads one photo per wall (multipart: `images` + one
               `walls` value per image). Photos are saved, then the room_scout node finds the
               openings. If it is unsure about a wall, the answer asks for another photo of it,
               at most 3 times per wall (docs/API.md retry limit).
GET /image     screen 2: the saved photo, owner only (the browser cannot read data/uploads itself).
PATCH /corners screen 2: the 4 corners of the photographed wall, tapped by the user (top-left,
               top-right, bottom-right, bottom-left, in pixels). The render uses them to find
               the real camera, so furniture lands at its real size against the wall. The room
               scout then runs again, so each door and window lands on the wall it is really on.
PATCH /openings screen 2: the user's corrected list of openings. Every opening in it counts as
               confirmed, and room_scout never moves a confirmed opening again.
POST /render   screen 6: runs the render node on the current design and returns the new render.
GET /renders/{render_id}/image   screen 6: the saved render image, owner only.
GET /renders/{render_id}/camera  screen 6: the camera the render was taken from and the layout it shows,
               so the walk-around 3D paints the realistic photo back onto the 3D.

Uploaded photos are data, never instructions. EXIF (GPS, phone model) is dropped on save.
"""

from __future__ import annotations

import asyncio
import io
import json
import math
from typing import get_args

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field, ValidationError

from backend.app import store
from backend.app.errors import ApiError
from backend.app.routes.auth import current_user
from backend.graph.state import initial_state
from backend.nodes import render as render_node
from backend.nodes import room_scout as scout
from backend.schemas.api import ErrorResponse, User
from backend.schemas.room import Opening, Photo, Render, Room, Wall

router = APIRouter(prefix="/rooms/{room_id}", tags=["photos"])

MAX_IMAGES = 8
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_SIDE_PX = 2048          # big phone photos are shrunk: faster YOLO, smaller files
WALLS: tuple[str, ...] = get_args(Wall)

_ERRORS = {401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}


class PhotosResponse(BaseModel):
    openings: list[Opening]
    needs_more_photos: bool
    message: str | None = None


class OpeningsUpdate(BaseModel):
    openings: list[Opening] = Field(max_length=30)


class CornersUpdate(BaseModel):
    corners: list[tuple[float, float]] = Field(min_length=4, max_length=4)


class RenderResponse(BaseModel):
    render: Render | None      # None when nothing could be rendered (see message)
    message: str


class RenderCamera(BaseModel):
    """A pinhole camera (backend/tools/render.py Camera): room point P in cm -> R @ P + T (x right,
    y down, z forward), pixel u = cx + f * x / z, v = cy + f * y / z, on a photo width x height."""
    R: list[list[float]]
    T: list[float]
    f: float
    cx: float
    cy: float
    width: int
    height: int
    # the placed items the render shows: [product_id, x_cm, y_cm, rotation_deg]; None for renders
    # made before this was saved (taken as showing the current design)
    layout: list[tuple[str, float, float, float]] | None = None
    # indexes (in room.items) of pieces this render leaves out: where the photographer stood or right beside
    # them (a wardrobe next to the phone); no product dot and no painting on them
    hidden: list[int] = Field(default_factory=list)


def detector_dep():
    """The YOLO detector, or None until weights exist. Tests override this with a fake."""
    return scout.default_detector()


def render_models_dep():
    """(renderer, checker): fal.ai if FAL_KEY is set, Gemini check if GEMINI_API_KEY is set. Tests override this."""
    return render_node.default_models()


def _room(room_id: str, user: User) -> Room:
    """The room, or 404 unless it belongs to the signed-in user."""
    return store.get_room_for_user(room_id, user.id)


def _clean_jpeg(data: bytes, name: str) -> bytes:
    """Readable image -> upright JPEG without EXIF, longest side <= MAX_SIDE_PX."""
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except (UnidentifiedImageError, OSError):
        raise ApiError(422, "invalid_image", f"{name} is not a readable image") from None
    img.thumbnail((MAX_SIDE_PX, MAX_SIDE_PX))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=90)   # no exif= argument: metadata is dropped
    return out.getvalue()


def photo_asks(room: Room, walls: list[str]) -> int:
    """How often we already asked for these walls: extra photos beyond the first one."""
    return max((sum(p.wall == w for p in room.photos) - 1 for w in walls), default=0)


@router.post("/photos", response_model=PhotosResponse, responses=_ERRORS)
async def upload_photos(
    room_id: str,
    images: list[UploadFile] = File(...),
    walls: list[str] = Form(...),
    detector=Depends(detector_dep),
    user: User = Depends(current_user),
) -> PhotosResponse:
    room = _room(room_id, user)  # 404 before reading any bytes
    if len(images) > MAX_IMAGES:
        raise ApiError(422, "invalid_image", f"Send at most {MAX_IMAGES} photos")
    if len(walls) != len(images):
        raise ApiError(422, "invalid_request", "Send one wall (north, east, south, west) per photo")
    bad = [w for w in walls if w not in WALLS]
    if bad:
        raise ApiError(422, "invalid_request", f"Unknown wall {bad[0]!r}: use north, east, south or west")

    # this reads and cleans every photo before saving any, so one bad file saves nothing
    cleaned: list[bytes] = []
    for img in images:
        if not (img.content_type or "").startswith("image/"):
            raise ApiError(422, "invalid_image", f"{img.filename} is not an image")
        data = await img.read()
        if len(data) > MAX_IMAGE_BYTES:
            raise ApiError(422, "invalid_image", f"{img.filename} is larger than 15 MB")
        cleaned.append(_clean_jpeg(data, img.filename or "photo"))

    # this saves the files and adds them to the Room state's photos
    photos = list(room.photos)
    for data, wall in zip(cleaned, walls):
        pid = f"ph_{len(photos) + 1}"
        photo = Photo(id=pid, url=f"/uploads/{room.id}/{pid}.jpg", wall=wall)
        path = scout.photo_path(photo)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        photos.append(photo)
    room = store.save_room(room.model_copy(update={"photos": photos}))

    # this runs the room scout node (YOLO is slow, so off the event loop)
    out = await run_in_threadpool(scout.room_scout, initial_state(room), detector)
    room = store.save_room(out["room"])

    unsure = scout.unsure_walls(room.openings)
    message = scout.photo_request(room.openings, photo_asks(room, unsure))
    asking = message is not None and "add a photo" in message
    return PhotosResponse(openings=room.openings, needs_more_photos=asking, message=message)


@router.get("/photos/{photo_id}/image", response_class=FileResponse,
            responses={200: {"content": {"image/jpeg": {}}}, **_ERRORS})
def photo_image(room_id: str, photo_id: str, user: User = Depends(current_user)) -> FileResponse:
    """The saved photo itself, for screen 2 (tap the wall corners). Only the room's owner gets it."""
    room = _room(room_id, user)
    photo = next((p for p in room.photos if p.id == photo_id), None)
    path = scout.photo_path(photo) if photo else None
    if path is None or not path.exists():
        raise ApiError(404, "room_not_found", f"No photo {photo_id} in this room")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})


@router.get("/renders/{render_id}/image", response_class=FileResponse,
            responses={200: {"content": {"image/png": {}}}, **_ERRORS})
def render_image(room_id: str, render_id: str, user: User = Depends(current_user)) -> FileResponse:
    """A saved render, for screen 6's render tab. Only the room's owner gets it."""
    room = _room(room_id, user)
    if not any(r.id == render_id for r in room.renders):
        raise ApiError(404, "room_not_found", f"No render {render_id} in this room")
    path = render_node.renders_dir() / room.id / f"{render_id}.png"
    if not path.exists():
        raise ApiError(404, "room_not_found", f"No render {render_id} in this room")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/renders/{render_id}/camera", response_model=RenderCamera, responses=_ERRORS)
def render_camera(room_id: str, render_id: str, user: User = Depends(current_user)) -> RenderCamera:
    """Where the render's photo was taken from, for the walk-around 3D on screen 6. Saved with the render
    (render_node.view_meta); older renders get it worked out again from their photo. Owner only."""
    room = _room(room_id, user)
    render = next((r for r in room.renders if r.id == render_id), None)
    if render is None:
        raise ApiError(404, "room_not_found", f"No render {render_id} in this room")
    meta_path = render_node.renders_dir() / room.id / f"{render_id}.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text())
        return RenderCamera(**meta["camera"], layout=meta.get("layout"), hidden=meta.get("hidden") or [])
    photo = next((p for p in room.photos if p.id == render.source_photo), None)
    path = scout.photo_path(photo) if photo else None
    if path is None or not path.exists():
        raise ApiError(404, "room_not_found", f"No photo for render {render_id}")
    from backend.tools import render as rt   # here: keeps this route module light
    with Image.open(path) as img:
        size = img.size
    return RenderCamera(**rt.camera_json(rt.camera(photo.wall, room.room, size, photo.corners), size))


@router.get("/walls/{wall}/texture", responses={200: {"content": {"image/jpeg": {}}}, **_ERRORS})
def wall_texture(room_id: str, wall: Wall, user: User = Depends(current_user)) -> Response:
    """The newest photo of this wall, straightened with its 4 corners into the wall's real shape, for the
    walk-around 3D on screen 6. 404 when the wall has no photo with corners. Only the room's owner gets it."""
    room = _room(room_id, user)
    photo = next((p for p in reversed(room.photos) if p.wall == wall and p.corners), None)
    path = scout.photo_path(photo) if photo else None
    if path is None or not path.exists():
        raise ApiError(404, "room_not_found", f"No {wall} wall photo with corners in this room")
    from backend.tools.render import wall_texture as straighten   # here: keeps this route module light
    with Image.open(path) as img:
        flat = straighten(ImageOps.exif_transpose(img), photo.corners, wall, room.room)
    buf = io.BytesIO()
    flat.save(buf, format="JPEG", quality=88)
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"})


@router.patch("/photos/{photo_id}/corners", response_model=Photo, responses=_ERRORS)
def update_corners(room_id: str, photo_id: str, body: CornersUpdate, detector=Depends(detector_dep),
                   user: User = Depends(current_user)) -> Photo:
    room = _room(room_id, user)
    if not any(p.id == photo_id for p in room.photos):
        raise ApiError(422, "invalid_request", f"No photo {photo_id} in this room")
    # this keeps the taps on the photo (a little outside is fine: a corner can be just off the edge)
    size = Image.open(scout.photo_path(next(p for p in room.photos if p.id == photo_id))).size
    for x, y in body.corners:
        if not (math.isfinite(x) and math.isfinite(y)) or not (
                -0.25 * size[0] <= x <= 1.25 * size[0] and -0.25 * size[1] <= y <= 1.25 * size[1]):
            raise ApiError(422, "invalid_request", "Each corner must be on the photo")
    photos = [p.model_copy(update={"corners": body.corners}) if p.id == photo_id else p for p in room.photos]
    saved = store.save_room(room.model_copy(update={"photos": photos}))
    # this runs the room scout again: with the corners, each door and window lands on its real wall
    # (openings the user confirmed are kept as they are)
    saved = store.save_room(scout.room_scout(initial_state(saved), detector)["room"])
    return next(p for p in saved.photos if p.id == photo_id)


@router.patch("/openings", response_model=list[Opening], responses=_ERRORS)
def update_openings(room_id: str, body: OpeningsUpdate, user: User = Depends(current_user)) -> list[Opening]:
    room = _room(room_id, user)
    confirmed = [o.model_copy(update={"confirmed": True}) for o in body.openings]
    try:
        saved = store.save_room(room.model_copy(update={"openings": confirmed}))
    except ValidationError as exc:   # e.g. an opening sticks out past the end of its wall
        raise ApiError(422, "invalid_request", exc.errors()[0]["msg"]) from None
    return saved.openings


_RENDERING: dict[tuple, asyncio.Future] = {}   # renders running now, by room, walls, layout and photos


@router.post("/render", response_model=RenderResponse, responses=_ERRORS)
async def make_render(room_id: str, all_walls: bool = False, models=Depends(render_models_dep),
                      user: User = Depends(current_user)) -> RenderResponse:
    """all_walls=true: one realistic photo per wall photo (the 360 view), made side by side; `render` is the
    last one, GET /rooms/{id} has them all. Else one photo of the wall that shows the most furniture."""
    room = _room(room_id, user)
    # One paid render per room and design: a second request for the same room, walls and layout (a double
    # click, the tab opened again) waits for the one already running and gets its result, it pays nothing.
    key = (room.id, all_walls, json.dumps([i.model_dump(mode="json") for i in room.items], sort_keys=True),
           tuple(p.id for p in room.photos))
    job = _RENDERING.get(key)
    if job is None:
        async def run():
            # this runs the render node (image model calls are slow, so off the event loop)
            out = await run_in_threadpool(render_node.render, initial_state(room), models, all_walls)
            return out, store.save_room(out["room"])
        job = asyncio.ensure_future(run())
        _RENDERING[key] = job
        job.add_done_callback(lambda _: _RENDERING.pop(key, None))
    out, saved = await asyncio.shield(job)      # shield: a closed browser tab does not stop a paid render
    new = saved.renders[-1] if len(saved.renders) > len(room.renders) else None
    return RenderResponse(render=new, message=out["events"][-1].text)
