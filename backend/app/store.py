"""
store.py

Owner: Ahmed
Purpose: TEMPORARY in-memory Room store so routes can return mock data.
Seeded with data/rooms/sample_room.json (id "room_01"). Replaced by Postgres later;
routes only call get_room / save_room, so the swap stays inside this file.
"""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

from backend.app.errors import ApiError
from backend.schemas.room import Room

SAMPLE_ROOM = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"

_rooms: dict[str, Room] = {}


def _seed() -> None:
    room = Room.model_validate(json.loads(SAMPLE_ROOM.read_text(encoding="utf-8")))
    _rooms[room.id] = room


def get_room(room_id: str) -> Room:
    if room_id not in _rooms:
        raise ApiError(404, "room_not_found", f"No room with id {room_id!r}")
    return _rooms[room_id]


def save_room(room: Room) -> Room:
    # Re-validate the whole state (cross-checks included) before every write.
    room = Room.model_validate(room.model_dump(by_alias=True))
    _rooms[room.id] = room
    return room


def new_room_id() -> str:
    return f"room_{uuid4().hex[:8]}"


_seed()
