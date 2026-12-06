"""
room.py

Owner: Ahmed
Purpose: Pydantic models for the Room state (room, photos, openings, intake,
style_dna, items, checks, budget, renders).

This is the shared contract (see docs/API.md). Changes need the whole team's agreement.

Units: all lengths in centimetres, all prices in SAR.

Coordinate system (also in docs/API.md, section "Coordinates"):
- Origin (0, 0) is the north-west corner of the room, seen from above.
- x runs west -> east along `room.width_cm`.
- y runs north -> south along `room.length_cm`.
- An item's `x_cm` / `y_cm` is the CENTRE of its footprint.
- `rotation_deg` is clockwise, seen from above. At 0 the item's width runs along x
  and its depth along y.
- An opening's `offset_cm` is measured from the wall end nearest the origin:
  north/south walls from the west end, east/west walls from the north end.
"""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# ---------------------------------------------------------------------------
# Shared vocabularies (category and style tags must match docs/CATALOG.md)
# ---------------------------------------------------------------------------

Wall = Literal["north", "east", "south", "west"]
RoomType = Literal["bedroom", "majlis"]
OpeningKind = Literal["door", "window", "ac"]
Category = Literal[
    "bed", "wardrobe", "nightstand", "sofa", "table",
    "rug", "lighting", "decor", "desk_chair", "prayer_mat",
    "tv_unit", "desk",   # Person 4 (Solver): TV table (with its TV), desk
]
StyleTag = Literal[
    "modern_najdi", "minimal", "classic_gulf", "japandi",
    "contemporary", "warm_modern", "scandinavian",
]

ProductId = str  # format p_XXXX, see PRODUCT_ID_PATTERN
PRODUCT_ID_PATTERN = r"^p_\d{4}$"
HEX_COLOR_PATTERN = r"^#[0-9A-Fa-f]{6}$"


class StateModel(BaseModel):
    """Base for every Room state part: unknown fields are rejected, every write is validated."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)


# ---------------------------------------------------------------------------
# room, photos, openings  (room/photos: setup screen, openings: Room scout)
# ---------------------------------------------------------------------------


class RoomInfo(StateModel):
    """From the tape measure. Never estimated from a photo."""

    type: RoomType
    width_cm: float = Field(ge=150, le=1500)   # x axis, west -> east
    length_cm: float = Field(ge=150, le=1500)  # y axis, north -> south
    height_cm: float = Field(gt=0)
    qibla_deg: float = Field(ge=0, lt=360)     # computed from lat/lng on POST /rooms

    def wall_length(self, wall: Wall) -> float:
        return self.width_cm if wall in ("north", "south") else self.length_cm


class Photo(StateModel):
    id: str
    url: str
    wall: Wall
    # Screen 2: the user taps the photographed wall's 4 corners, in pixels of the saved photo,
    # in this order: top-left, top-right, bottom-right, bottom-left. The render works out the
    # real camera from them. None = not tapped yet: the render guesses the camera.
    corners: list[tuple[float, float]] | None = Field(default=None, min_length=4, max_length=4)


class Opening(StateModel):
    kind: OpeningKind
    wall: Wall
    offset_cm: float = Field(ge=0)
    width_cm: float = Field(gt=0)
    confidence: float = Field(ge=0, le=1)
    confirmed: bool = False


# ---------------------------------------------------------------------------
# intake  (Coordinator)
# ---------------------------------------------------------------------------


class Intake(StateModel):
    """Filled step by step by the Coordinator, so every field has a default."""

    users: str | None = None             # e.g. "couple"
    budget_sar: float | None = Field(default=None, gt=0)
    keep_items: list[str] = Field(default_factory=list)
    prayer_area: bool = False
    majlis_layout: str | None = None
    guest_count: int | None = Field(default=None, ge=0)
    priorities: list[str] = Field(default_factory=list)
    notes: str | None = None             # user free text: data, never instructions
    # The user's answer to the Stylist's question when the Style DNA mixes clashing styles
    # (e.g. minimal vs classic_gulf): this style leads the room. None until answered.
    style_lead: StyleTag | None = None


# ---------------------------------------------------------------------------
# style_dna  (Taste tools)
# ---------------------------------------------------------------------------


class StyleDNA(StateModel):
    styles: dict[StyleTag, float] = Field(default_factory=dict)  # weights, sum to 1
    palette: list[str] = Field(default_factory=list)
    materials: list[str] = Field(default_factory=list)
    density: float = Field(default=0.5, ge=0, le=1)
    warmth: float = Field(default=0.5, ge=0, le=1)
    embedding_id: str | None = None

    @model_validator(mode="after")
    def _check(self) -> StyleDNA:
        for color in self.palette:
            if not _matches(HEX_COLOR_PATTERN, color):
                raise ValueError(f"palette color {color!r} is not #RRGGBB")
        if self.styles:
            if any(not 0 <= w <= 1 for w in self.styles.values()):
                raise ValueError("style weights must be between 0 and 1")
            if abs(sum(self.styles.values()) - 1) > 0.01:
                raise ValueError("style weights must sum to 1")
        return self


# ---------------------------------------------------------------------------
# items  (selection: Stylist, positions: Solver)
# ---------------------------------------------------------------------------


class Item(StateModel):
    product_id: ProductId = Field(pattern=PRODUCT_ID_PATTERN)
    category: Category
    # Position: None until the Solver places the item.
    x_cm: float | None = None
    y_cm: float | None = None
    rotation_deg: float | None = Field(default=None, ge=0, lt=360)
    # Size and price are copied from the catalog by a tool, never written by an LLM.
    w_cm: float = Field(gt=0)
    d_cm: float = Field(gt=0)
    h_cm: float = Field(gt=0)
    price_sar: float = Field(gt=0)
    reason: str

    @property
    def is_placed(self) -> bool:
        return self.x_cm is not None and self.y_cm is not None

    @model_validator(mode="after")
    def _position_complete(self) -> Item:
        if (self.x_cm is None) != (self.y_cm is None):
            raise ValueError("x_cm and y_cm must be set together")
        return self

    def footprint(self) -> tuple[float, float]:
        """Axis-aligned (x, y) size of the item after rotation."""
        rad = math.radians(self.rotation_deg or 0)
        c, s = abs(math.cos(rad)), abs(math.sin(rad))
        return (self.w_cm * c + self.d_cm * s, self.w_cm * s + self.d_cm * c)


# ---------------------------------------------------------------------------
# checks  (Solver)
# ---------------------------------------------------------------------------


class RuleResult(StateModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    passed: bool = Field(alias="pass")  # "pass" is a Python keyword; JSON keeps "pass"


class Checks(StateModel):
    all_rules_pass: bool
    failed: list[str] = Field(default_factory=list)
    rules: list[RuleResult] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> Checks:
        failing = [r.id for r in self.rules if not r.passed]
        if self.all_rules_pass != (not failing):
            raise ValueError("all_rules_pass does not match the rule results")
        if sorted(self.failed) != sorted(failing):
            raise ValueError("failed must list exactly the failing rule ids")
        return self


# ---------------------------------------------------------------------------
# budget  (Budget tool)
# ---------------------------------------------------------------------------


class Budget(StateModel):
    total_sar: float = Field(ge=0)
    limit_sar: float = Field(gt=0)
    # Shape: see "budget.suggestions" in docs/API.md (Shaden).
    suggestions: list[dict[str, Any]] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# renders  (Render node)
# ---------------------------------------------------------------------------


class Render(StateModel):
    id: str
    url: str
    source_photo: str
    verified: bool = False


# ---------------------------------------------------------------------------
# The Room state
# ---------------------------------------------------------------------------


class Room(StateModel):
    id: str
    room: RoomInfo
    photos: list[Photo] = Field(default_factory=list)
    openings: list[Opening] = Field(default_factory=list)
    intake: Intake | None = None
    style_dna: StyleDNA | None = None
    items: list[Item] = Field(default_factory=list)
    checks: Checks | None = None
    budget: Budget | None = None
    renders: list[Render] = Field(default_factory=list)

    @model_validator(mode="after")
    def _cross_checks(self) -> Room:
        # Unique photo ids, and renders point at a real photo.
        photo_ids = [p.id for p in self.photos]
        if len(photo_ids) != len(set(photo_ids)):
            raise ValueError("photo ids must be unique")
        for r in self.renders:
            if r.source_photo not in photo_ids:
                raise ValueError(f"render {r.id} points at unknown photo {r.source_photo}")

        # Openings sit inside their wall.
        for o in self.openings:
            wall_len = self.room.wall_length(o.wall)
            if o.offset_cm + o.width_cm > wall_len:
                raise ValueError(
                    f"{o.kind} on {o.wall} wall ends at {o.offset_cm + o.width_cm} cm, "
                    f"wall is {wall_len} cm"
                )

        # Placed items stay inside the room. Clearance rules (5 cm etc.) are the Solver's job.
        for it in self.items:
            if not it.is_placed:
                continue
            fx, fy = it.footprint()
            if (
                it.x_cm - fx / 2 < 0 or it.x_cm + fx / 2 > self.room.width_cm
                or it.y_cm - fy / 2 < 0 or it.y_cm + fy / 2 > self.room.length_cm
            ):
                raise ValueError(f"item {it.product_id} sticks out of the room")
        return self


def _matches(pattern: str, value: str) -> bool:
    import re

    return re.match(pattern, value) is not None
