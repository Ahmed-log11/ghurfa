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
from datetime import datetime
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
    # Accounts
    "unauthorized",         # missing, invalid or expired token
    "invalid_credentials",  # sign-in with a wrong email or password
    "email_taken",          # sign-up with an email that already has an account
    "invalid_google_token",  # POST /auth/google: bad or expired token, wrong audience, email not verified
    "google_disabled",       # POST /auth/google while GOOGLE_CLIENT_ID is not set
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


class RoomSummary(BaseModel):
    """One row of GET /rooms (the signed-in user's saved rooms)."""

    id: str
    type: RoomType
    width_cm: float
    length_cm: float
    # Design steps done, 0-7 (7 = finished); see room_step in routes/rooms.py.
    step: int = Field(ge=0, le=7)
    # budget.total_sar once the Budget tool has run (catalog prices), else None.
    total_sar: float | None = None
    # Id of the room's latest render (GET /rooms/{id}/renders/{render_id}/image), else None.
    cover_render_id: str | None = None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Accounts  (email + password, bearer token)
# ---------------------------------------------------------------------------

# Same check as the sign-in screen (frontend/components/auth/Auth.tsx).
EMAIL_PATTERN = r"^[^\s@]+@[^\s@]+\.[^\s@]+$"


def _clean_email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not re.match(EMAIL_PATTERN, value):
        raise ValueError("not a valid email")
    return value


class SignUpRequest(ApiModel):
    """POST /auth/signup."""

    name: str = Field(min_length=1, max_length=80)
    email: str
    password: str = Field(min_length=8, max_length=128)

    @model_validator(mode="after")
    def _normalise(self) -> SignUpRequest:
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("name: must not be empty")
        self.email = _clean_email(self.email)
        return self


class SignInRequest(ApiModel):
    """POST /auth/signin."""

    email: str
    password: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def _normalise(self) -> SignInRequest:
        self.email = _clean_email(self.email)
        return self


class GoogleSignInRequest(ApiModel):
    """POST /auth/google. `credential` is the ID token from Google Identity Services."""

    credential: str = Field(min_length=1, max_length=8192)


class User(BaseModel):
    """GET /auth/me. Never includes the password hash."""

    id: str
    name: str
    email: str
    created_at: datetime


class AuthResponse(BaseModel):
    """POST /auth/signup, /auth/signin and /auth/google. Send the token as `Authorization: Bearer <token>`."""

    token: str
    token_type: Literal["bearer"] = "bearer"
    user: User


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


class ShadesRequest(ApiModel):
    """POST /rooms/{id}/taste/shades: the colour the user picked first."""

    color: str = Field(pattern=HEX_COLOR_PATTERN)


class ShadesResponse(BaseModel):
    shades: list[str]  # 7 shades, light to dark; the colour itself is one of them


class SuggestRequest(ApiModel):
    """POST /rooms/{id}/taste/suggest: the shade the user picked, and the language for names."""

    color: str = Field(pattern=HEX_COLOR_PATTERN)
    lang: Literal["ar", "en"] = "ar"


class SuggestedPalette(BaseModel):
    name: str
    why: str
    colors: list[str]  # 5 colours, the user's colour among them


class SuggestResponse(BaseModel):
    palettes: list[SuggestedPalette]  # always 3
    source: Literal["agent", "rules"]  # agent = Claude made them; rules = no Claude (or it failed)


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
