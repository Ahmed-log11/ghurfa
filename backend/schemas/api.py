"""
api.py

Owner: Ahmed
Purpose: Pydantic models for API requests and responses (see docs/API.md).

Scope: Ahmed's endpoints only (rooms, taste, assist) and the shared error format.
Person 2/3/4 add their own request/response models for photos, design and shopping.

Room-state models (Room, StyleDNA, ...) live in room.py and are reused here, never copied.
Units: lengths in cm, prices in SAR.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.schemas.room import HEX_COLOR_PATTERN, RoomType, StyleDNA


class ApiModel(BaseModel):
    """Base for request bodies: unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Errors  (docs/API.md section 4)
# ---------------------------------------------------------------------------

ErrorCode = Literal[
    # From docs/API.md
    "invalid_dimensions",
    "invalid_image",
    "low_confidence",
    "no_fit",
    "over_budget",
    "off_topic",
    "room_not_found",   # GET/POST on an unknown room id
    "invalid_request",  # body fails validation for a reason other than dimensions
]


class ErrorDetail(BaseModel):
    code: ErrorCode
    message: str


class ErrorResponse(BaseModel):
    """{"error": {"code": "...", "message": "..."}}"""

    error: ErrorDetail


# ---------------------------------------------------------------------------
# Rooms
# ---------------------------------------------------------------------------


class CreateRoomRequest(ApiModel):
    """POST /rooms. Size ranges are checked by RoomInfo (room.py), the single source of truth."""

    type: RoomType
    width_cm: float
    length_cm: float
    height_cm: float
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


# Response: Room (room.py)


# ---------------------------------------------------------------------------
# Taste
# ---------------------------------------------------------------------------


class PaletteRequest(ApiModel):
    """POST /rooms/{id}/taste/palette: exactly one of preset_id or colors."""

    preset_id: str | None = None
    colors: list[str] | None = Field(default=None, min_length=1, max_length=8)

    @model_validator(mode="after")
    def _one_of(self) -> PaletteRequest:
        if (self.preset_id is None) == (self.colors is None):
            raise ValueError("send exactly one of preset_id or colors")
        if self.colors:
            bad = [c for c in self.colors if not re.match(HEX_COLOR_PATTERN, c)]
            if bad:
                raise ValueError(f"colors must be #RRGGBB, got {bad}")
        return self


# Response: StyleDNA (room.py)


class InspirationResponse(BaseModel):
    """POST /rooms/{id}/taste/inspiration (multipart)."""

    image_ids: list[str]
    style_dna: StyleDNA


class PickRequest(ApiModel):
    """POST /rooms/{id}/taste/pick: one this-or-that choice."""

    pair_id: str
    chosen: Literal["a", "b"]


# Response: StyleDNA (room.py). GET /rooms/{id}/taste returns StyleDNA or null.


# ---------------------------------------------------------------------------
# Assist
# ---------------------------------------------------------------------------


class AssistRequest(ApiModel):
    """POST /assist. `message` is user text: data, never instructions."""

    room_id: str | None = None
    screen: str = Field(min_length=1, max_length=40)
    message: str = Field(min_length=1, max_length=1000)


class AssistResponse(BaseModel):
    """Assist only answers; design changes go through /edit."""

    reply: str
