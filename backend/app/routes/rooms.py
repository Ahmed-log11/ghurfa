"""
rooms.py

Owner: Ahmed
Purpose: POST /rooms, GET /rooms/{id}.
Writes (Room state): room

Stub: stores rooms in memory (backend/app/store.py). qibla_deg is computed for real.
"""

from __future__ import annotations

import math

from fastapi import APIRouter
from pydantic import ValidationError

from backend.app import store
from backend.app.errors import ApiError
from backend.schemas.api import CreateRoomRequest, ErrorResponse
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
    responses={422: {"model": ErrorResponse}},
)
def create_room(body: CreateRoomRequest) -> Room:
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
    return store.save_room(Room(id=store.new_room_id(), room=info))


@router.get("/{room_id}", response_model=Room, responses={404: {"model": ErrorResponse}})
def get_room(room_id: str) -> Room:
    return store.get_room(room_id)
