"""
taste.py

Owner: Ahmed
Purpose: Taste tools: palette presets and custom colours, inspiration images, and combining
both into one Style DNA.
Writes (Room state): style_dna (through the taste routes; the tools themselves are pure)

Tools (declared with @tool, see backend/tools/registry.py):
- taste_palette_presets: the curated palettes, with warmth
- taste_palette:         preset id or custom colours -> palette + warmth
- taste_combine:         palette + inspiration signals -> StyleDNA

Service functions used by backend/app/routes/taste.py:
- set_palette(room_id, current, args)
- add_inspiration(room_id, current, images, vision_llm, embedder)

TEMPORARY: per-room inspiration readings and CLIP vectors are kept in memory here, like
backend/app/store.py. They move to Postgres/pgvector later. Person 3 reads the taste
vector with get_taste_embedding(style_dna.embedding_id).
"""

from __future__ import annotations

import colorsys
import math
import re
import threading
from dataclasses import dataclass, field
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator

from backend.schemas.api import PaletteRequest
from backend.schemas.room import HEX_COLOR_PATTERN, StyleDNA, StyleTag
from backend.tools.registry import registry, tool
from ml.taste.style_dna import (
    Embedder,
    ImageReading,
    describe_image,
    mean_embedding,
    normalize_styles,
    summarize,
)

PALETTE_PRESETS: dict[str, list[str]] = {
    "warm_najdi": ["#E8DCC8", "#B85C38", "#8A5A3C", "#3E3A33"],
    "calm_minimal": ["#F4F1EC", "#D9D4CC", "#9A958C", "#2F2F2F"],
    "classic_gulf": ["#F2E6D0", "#C9A86A", "#7A1F2B", "#2B2A28"],
}

PALETTE_WEIGHT = 0.7  # warmth: the user's chosen palette counts more than inspiration colours
DEFAULT_WARMTH = 0.5
DEFAULT_DENSITY = 0.5


# ---------------------------------------------------------------------------
# Warmth
# ---------------------------------------------------------------------------


def palette_warmth(colors: list[str]) -> float:
    """0 = cool, 1 = warm. Hue decides the direction, saturation how much it counts.

    Orange (30°) pulls to 1, blue (210°) to 0. Greys, whites and near-blacks stay near 0.5.
    """
    if not colors:
        return DEFAULT_WARMTH
    scores = []
    for c in colors:
        r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
        h, s, v = colorsys.rgb_to_hsv(r, g, b)
        pull = math.cos(math.radians(h * 360 - 30))
        scores.append(0.5 + 0.5 * pull * s * min(1.0, v * 1.5))
    warmth = sum(scores) / len(scores)
    return round(min(1.0, max(0.0, warmth)), 2)


# ---------------------------------------------------------------------------
# Tool: taste_palette_presets
# ---------------------------------------------------------------------------


class PalettePresetsIn(BaseModel):
    pass


class PalettePreset(BaseModel):
    id: str
    colors: list[str]
    warmth: float = Field(ge=0, le=1)


class PalettePresetsOut(BaseModel):
    presets: list[PalettePreset]


@tool(
    name="taste_palette_presets",
    description="List the curated colour palettes the user can pick on the taste screen, "
    "each with its colours and how warm it feels (0 cool, 1 warm).",
    input=PalettePresetsIn,
    output=PalettePresetsOut,
)
def taste_palette_presets(_: PalettePresetsIn) -> PalettePresetsOut:
    return PalettePresetsOut(presets=[
        PalettePreset(id=k, colors=v, warmth=palette_warmth(v)) for k, v in PALETTE_PRESETS.items()
    ])


# ---------------------------------------------------------------------------
# Tool: taste_palette
# ---------------------------------------------------------------------------


class PaletteIn(PaletteRequest):
    """Same body as POST /taste/palette, plus: preset_id must be a known preset."""

    @model_validator(mode="after")
    def _known_preset(self) -> PaletteIn:
        if self.preset_id is not None and self.preset_id not in PALETTE_PRESETS:
            raise ValueError(f"Unknown preset_id {self.preset_id!r}; known: {sorted(PALETTE_PRESETS)}")
        return self


class PaletteOut(BaseModel):
    palette: list[str]
    warmth: float = Field(ge=0, le=1)


@tool(
    name="taste_palette",
    description="Turn a palette preset id, or custom #RRGGBB colours, into the user's palette "
    "and its warmth (0 cool, 1 warm). Send exactly one of preset_id or colors.",
    input=PaletteIn,
    output=PaletteOut,
)
def taste_palette(args: PaletteIn) -> PaletteOut:
    colors = PALETTE_PRESETS[args.preset_id] if args.preset_id else [c.upper() for c in args.colors]
    return PaletteOut(palette=list(colors), warmth=palette_warmth(colors))


# ---------------------------------------------------------------------------
# Tool: taste_combine
# ---------------------------------------------------------------------------


class CombineIn(BaseModel):
    palette: list[str] = Field(default_factory=list, max_length=8)  # chosen by the user
    styles: dict[StyleTag, float] = Field(default_factory=dict)     # from inspiration
    inspiration_colors: list[str] = Field(default_factory=list, max_length=8)
    materials: list[str] = Field(default_factory=list, max_length=8)
    density: float | None = Field(default=None, ge=0, le=1)
    embedding_id: str | None = None

    @field_validator("palette", "inspiration_colors")
    @classmethod
    def _hex(cls, v: list[str]) -> list[str]:
        bad = [c for c in v if not re.match(HEX_COLOR_PATTERN, c)]
        if bad:
            raise ValueError(f"colours must be #RRGGBB, got {bad}")
        return [c.upper() for c in v]


@tool(
    name="taste_combine",
    description="Combine the user's chosen palette with what their inspiration images show "
    "(styles, colours, materials, density) into one Style DNA.",
    input=CombineIn,
    output=StyleDNA,
)
def taste_combine(args: CombineIn) -> StyleDNA:
    # The palette the user chose wins; inspiration colours fill in only when there is none.
    palette = args.palette or args.inspiration_colors[:6]

    if args.palette and args.inspiration_colors:
        warmth = (
            PALETTE_WEIGHT * palette_warmth(args.palette)
            + (1 - PALETTE_WEIGHT) * palette_warmth(args.inspiration_colors)
        )
    else:
        warmth = palette_warmth(palette)

    return StyleDNA(
        styles=normalize_styles(args.styles),
        palette=palette,
        materials=args.materials,
        density=args.density if args.density is not None else DEFAULT_DENSITY,
        warmth=round(warmth, 2),
        embedding_id=args.embedding_id,
    )


# ---------------------------------------------------------------------------
# Per-room taste memory (TEMPORARY, in memory)
# ---------------------------------------------------------------------------


@dataclass
class _TasteSession:
    user_palette: list[str]
    image_ids: list[str] = field(default_factory=list)
    readings: list[ImageReading | None] = field(default_factory=list)
    embeddings: list[list[float]] = field(default_factory=list)


_sessions: dict[str, _TasteSession] = {}
_lock = threading.Lock()


def _session(room_id: str, current: StyleDNA | None) -> _TasteSession:
    # First touch: the palette already in the room (e.g. seeded data) counts as the user's.
    if room_id not in _sessions:
        _sessions[room_id] = _TasteSession(user_palette=list(current.palette) if current else [])
    return _sessions[room_id]


def embedding_id_for(room_id: str) -> str:
    return f"emb_{room_id}"


def get_taste_embedding(embedding_id: str) -> list[float] | None:
    """The user's taste as one CLIP vector (mean of their inspiration images), or None."""
    for room_id, s in _sessions.items():
        if embedding_id_for(room_id) == embedding_id:
            return mean_embedding(s.embeddings)
    return None


def forget_room(room_id: str) -> None:
    """Drop a room's taste memory (tests, or when a room is deleted)."""
    with _lock:
        _sessions.pop(room_id, None)


def _rebuild(room_id: str, s: _TasteSession, current: StyleDNA | None) -> StyleDNA:
    """Style DNA from the user's palette + every inspiration image so far."""
    insp = summarize(s.readings)
    fallback = current or StyleDNA()
    has_reading = insp.images_read > 0
    args = CombineIn(
        palette=s.user_palette,
        # No readable inspiration yet: keep what the room already had.
        styles=insp.styles if has_reading else fallback.styles,
        inspiration_colors=insp.colors,
        materials=insp.materials if has_reading else fallback.materials,
        density=insp.density if insp.density is not None else fallback.density,
        embedding_id=embedding_id_for(room_id) if s.embeddings else fallback.embedding_id,
    )
    return registry.call("taste_combine", args)


# ---------------------------------------------------------------------------
# Service functions (called by the routes)
# ---------------------------------------------------------------------------


def set_palette(room_id: str, current: StyleDNA | None, args: PaletteRequest | dict) -> StyleDNA:
    """Save the user's palette and rebuild the Style DNA. Raises ToolInputError on a bad preset."""
    out: PaletteOut = registry.call("taste_palette", args.model_dump() if isinstance(args, BaseModel) else args)
    with _lock:
        s = _session(room_id, current)
        s.user_palette = out.palette
        return _rebuild(room_id, s, current)


def add_inspiration(
    room_id: str,
    current: StyleDNA | None,
    images: list[bytes],
    vision_llm,
    embedder: Embedder,
) -> tuple[list[str], StyleDNA]:
    """Read prepared images (see ml.taste.style_dna.prepare_image) and rebuild the Style DNA.

    vision_llm may be None: images then only add CLIP vectors, the style reading is skipped.
    Slow (CLIP + one model call per image): routes run it in a thread.
    """
    vectors = embedder.embed_images(images)
    readings = [describe_image(vision_llm, img) if vision_llm is not None else None for img in images]
    ids = [f"insp_{uuid4().hex[:8]}" for _ in images]
    with _lock:
        s = _session(room_id, current)
        s.image_ids.extend(ids)
        s.readings.extend(readings)
        s.embeddings.extend(vectors)
        return ids, _rebuild(room_id, s, current)
