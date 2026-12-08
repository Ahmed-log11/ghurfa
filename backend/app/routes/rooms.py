"""
rooms.py

Owner: Ahmed
Purpose: POST /rooms, GET /rooms (my saved rooms, with progress, total and cover render),
GET /rooms/{id}, DELETE /rooms/{id}.
Writes (Room state): room

All of them need a signed-in user (routes/auth.py). A room belongs to the user who created it;
the owner is stored in the DB (store.py), not in the Room state.

DELETE removes the room row, then its files, best effort: the uploaded photos listed in
room.photos (room_scout.photo_path, under $GHURFA_UPLOADS_DIR/<room id>/) and the room's renders
folder (render.renders_dir()/<room id>/). Nothing outside those two room folders is touched.
The shared demo room (no owner) can be read by anyone but deleted by no one (404).
"""

from __future__ import annotations

import logging
import math
import re
import shutil
from typing import Any

from fastapi import APIRouter, Depends, Response
from pydantic import ValidationError

from backend.app import store
from backend.app.errors import ApiError
from backend.app.routes.auth import current_user
from backend.nodes import render as render_node
from backend.nodes import room_scout as scout
from backend.schemas.api import CreateRoomRequest, ErrorResponse, RoomSummary, User
from backend.schemas.room import Room, RoomInfo

router = APIRouter(prefix="/rooms", tags=["rooms"])
log = logging.getLogger(__name__)

# Room ids are made by store.new_room_id() ("room_" + hex); anything else is never used as a folder.
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")

KAABA_LAT, KAABA_LNG = 21.4225, 39.8262


def qibla_bearing(lat: float, lng: float) -> float:
    """Initial great-circle bearing to the Kaaba, degrees clockwise from north."""
    p1, p2 = math.radians(lat), math.radians(KAABA_LAT)
    dl = math.radians(KAABA_LNG - lng)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return round(math.degrees(math.atan2(x, y)) % 360, 1) % 360


def room_step(state: dict[str, Any]) -> int:
    """How many of the 7 design steps are done (7 = finished), read from a saved Room state.

    Steps, as the frontend shows them: 1 Room, 2 Doors & windows, 3 Questions, 4 Taste,
    5 Team at work, 6 Your room, 7 Shopping. The furthest step reached wins, so a room is
    never shown as going backwards when an earlier part is edited.
    Works on the raw stored dict so one old or odd row can't break the whole list.
    """
    checks = state.get("checks") or {}
    items = state.get("items") or []
    reached = [
        (7, bool(state.get("budget"))),                                   # shopping list priced
        (6, bool(checks.get("all_rules_pass"))),                         # layout passes every rule
        (5, bool(checks) and any(i.get("x_cm") is not None for i in items)),  # items placed and checked
        (4, bool(state.get("style_dna"))),                               # taste saved
        (3, state.get("intake") is not None),                            # questions started
        (2, any(o.get("confirmed") for o in state.get("openings") or [])),  # openings confirmed
        (1, state.get("room") is not None),                              # room size entered
    ]
    return next((step for step, done in reached if done), 0)


def room_total(state: dict[str, Any]) -> float | None:
    """budget.total_sar (from the Budget tool, catalog prices), or None before it has run."""
    budget = state.get("budget") or {}
    return budget.get("total_sar")


def cover_render_id(state: dict[str, Any]) -> str | None:
    """The id of the room's latest render (renders are appended, so the last one), else None."""
    renders = state.get("renders") or []
    last = renders[-1] if renders else None
    return last.get("id") if isinstance(last, dict) else None


def delete_room_files(room: Room) -> None:
    """Best effort: remove the room's uploaded photos and its renders folder. Missing = fine."""
    if not _SAFE_ID.match(room.id):
        log.warning("not deleting files of room with unexpected id %r", room.id)
        return
    for photo in room.photos:
        path = scout.photo_path(photo)
        if path.parent.name != room.id or path.resolve().parent.name != room.id:
            continue  # only files directly inside this room's own upload folder ("../" never passes)
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("could not delete photo %s: %s", path, exc)
        try:
            path.parent.rmdir()  # only if now empty
        except OSError:
            pass
    root = render_node.renders_dir()
    folder = root / room.id
    if folder.is_dir() and folder.resolve().parent == root.resolve():
        shutil.rmtree(folder, ignore_errors=True)


@router.post(
    "",
    response_model=Room,
    status_code=201,
    responses={401: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def create_room(body: CreateRoomRequest, user: User = Depends(current_user)) -> Room:
    try:
        info = RoomInfo(
            type=body.type,
            width_cm=body.width_cm,
            length_cm=body.length_cm,
            height_cm=body.height_cm,
            qibla_deg=qibla_bearing(body.lat, body.lng),
        )
    except ValidationError as exc:
        err = exc.errors()[0]
        raise ApiError(422, "invalid_dimensions", f"{err['loc'][-1]}: {err['msg']}") from exc
    return store.create_room(Room(id=store.new_room_id(), room=info), user.id)


@router.get("", response_model=list[RoomSummary], responses={401: {"model": ErrorResponse}})
def list_my_rooms(user: User = Depends(current_user)) -> list[RoomSummary]:
    summaries = []
    for row in store.list_rooms(user.id):
        state = row.pop("state")
        summaries.append(RoomSummary(
            **row, step=room_step(state), total_sar=room_total(state), cover_render_id=cover_render_id(state),
        ))
    return summaries


@router.get(
    "/{room_id}",
    response_model=Room,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def get_room(room_id: str, user: User = Depends(current_user)) -> Room:
    return store.get_room_for_user(room_id, user.id)


@router.delete(
    "/{room_id}",
    status_code=204,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def delete_room(room_id: str, user: User = Depends(current_user)) -> Response:
    room = store.get_room_for_user(room_id, user.id)  # 404: missing or someone else's
    # get_room_for_user also lets anyone read the ownerless demo room; only the owner may delete.
    if not any(r["id"] == room_id for r in store.list_rooms(user.id)):
        raise ApiError(404, "room_not_found", f"No room with id {room_id!r}")
    store.delete_room(room_id)
    delete_room_files(room)
    return Response(status_code=204)
