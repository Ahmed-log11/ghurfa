"""
rooms.py

Owner: Ahmed
Purpose: POST /rooms, GET /rooms (my saved rooms), GET /rooms/{id}.
Writes (Room state): room

All three need a signed-in user (routes/auth.py). A room belongs to the user who created it;
the owner is stored in the DB (store.py), not in the Room state.
"""

from __future__ import annotations

import math

from fastapi import APIRouter, Depends
from pydantic import ValidationError

from backend.app import store
from backend.app.errors import ApiError
from backend.app.routes.auth import current_user
from backend.schemas.api import CreateRoomRequest, ErrorResponse, RoomSummary, User
from backend.schemas.room import Room, RoomInfo

router = APIRouter(prefix="/rooms", tags=["rooms"])

KAABA_LAT, KAABA_LNG = 21.4225, 39.8262


def qibla_bearing(lat: float, lng: float) -> float:
    """Initial great-circle bearing to the Kaaba, degrees clockwise from north."""
    p1, p2 = math.radians(lat), math.radians(KAABA_LAT)
    dl = math.radians(KAABA_LNG - lng)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return round(math.degrees(math.atan2(x, y)) % 360, 1) % 360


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
    return [RoomSummary(**r) for r in store.list_rooms(user.id)]


@router.get(
    "/{room_id}",
    response_model=Room,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def get_room(room_id: str, user: User = Depends(current_user)) -> Room:
    return store.get_room_for_user(room_id, user.id)
