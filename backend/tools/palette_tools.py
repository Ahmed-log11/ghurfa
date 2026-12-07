"""
palette_tools.py

Owner: Raghad (taste screen, handed over by Ahmed)
Purpose: Colour tools for the taste screen's palette agent (backend/nodes/palette_agent.py):
shades of one colour, facts about a palette (lightness, warmth), the guardrail every suggested
palette must pass, and the rules' palettes used when Claude is not there.
Writes (Room state): nothing. The palette the user picks is saved by POST /taste/palette.

Tools (declared with @tool, see backend/tools/registry.py):
- taste_shades: one colour -> 7 shades of it, light to dark (the colour itself is one of them)

All colours are #RRGGBB, upper case.
"""

from __future__ import annotations

import colorsys
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from backend.schemas.room import HEX_COLOR_PATTERN
from backend.tools.registry import tool
from backend.tools.taste import palette_warmth

PALETTES = 3          # palettes the agent suggests
PALETTE_SIZE = 5      # colours in one palette
SHADES = 7            # shades of the picked colour
MIN_SPREAD = 0.35     # a usable room palette has a light and a dark colour (lightness 0..1)
MAX_SHADE_SAT = 0.45  # shades stay calm: no loud saturated tones
_LEVELS = [0.92, 0.82, 0.70, 0.58, 0.46, 0.34, 0.22]

Lang = Literal["ar", "en"]


# ---------------------------------------------------------------------------
# Colour maths
# ---------------------------------------------------------------------------


def _hls(color: str) -> tuple[float, float, float]:
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hls(r, g, b)


def _hex(h: float, l: float, s: float) -> str:
    r, g, b = colorsys.hls_to_rgb(h % 1, min(max(l, 0), 1), min(max(s, 0), 1))
    return "#" + "".join(f"{round(v * 255):02X}" for v in (r, g, b))


def lightness(color: str) -> float:
    return round(_hls(color)[1], 2)


def shades(color: str) -> list[str]:
    """7 calm shades of one colour, light to dark. The colour itself replaces the nearest level."""
    color = color.upper()
    h, l, s = _hls(color)
    calm = min(s, MAX_SHADE_SAT)
    out = [_hex(h, lv, calm * (1 - abs(lv - 0.5) * 0.6)) for lv in _LEVELS]
    nearest = min(range(SHADES), key=lambda i: abs(_LEVELS[i] - l))
    out[nearest] = color
    return out


# ---------------------------------------------------------------------------
# Tool: taste_shades
# ---------------------------------------------------------------------------


class ShadesIn(BaseModel):
    color: str = Field(pattern=HEX_COLOR_PATTERN)


class ShadesOut(BaseModel):
    shades: list[str]


@tool(
    name="taste_shades",
    description="Seven shades of one #RRGGBB colour, from light to dark. The colour itself is one of them.",
    input=ShadesIn,
    output=ShadesOut,
)
def taste_shades(args: ShadesIn) -> ShadesOut:
    return ShadesOut(shades=shades(args.color))


# ---------------------------------------------------------------------------
# Palettes and the guardrail
# ---------------------------------------------------------------------------


class Palette(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    why: str = Field(min_length=1, max_length=160)
    colors: list[str] = Field(min_length=PALETTE_SIZE, max_length=PALETTE_SIZE)

    @field_validator("colors")
    @classmethod
    def _hex(cls, v: list[str]) -> list[str]:
        bad = [c for c in v if not re.match(HEX_COLOR_PATTERN, c)]
        if bad:
            raise ValueError(f"colours must be #RRGGBB, got {bad}")
        return [c.upper() for c in v]


def light_to_dark(colors: list[str]) -> list[str]:
    """Walls first, depth last: the order the screen shows a palette in."""
    return sorted(colors, key=lightness, reverse=True)


def check_palettes(palettes: list[Palette], base: str) -> list[str]:
    """Why these palettes cannot be shown (empty list = they pass)."""
    base = base.upper()
    errors = []
    if len(palettes) != PALETTES:
        errors.append(f"send exactly {PALETTES} palettes, got {len(palettes)}")
    seen: list[set[str]] = []
    for i, p in enumerate(palettes, 1):
        if len(set(p.colors)) != len(p.colors):
            errors.append(f"palette {i}: a colour is repeated")
        if base not in p.colors:
            errors.append(f"palette {i}: must include the user's colour {base} exactly")
        levels = [lightness(c) for c in p.colors]
        if max(levels) - min(levels) < MIN_SPREAD:
            errors.append(f"palette {i}: needs a light and a dark colour (lightness spread "
                          f"{max(levels) - min(levels):.2f}, at least {MIN_SPREAD})")
        if set(p.colors) in seen:
            errors.append(f"palette {i}: same colours as an earlier palette")
        seen.append(set(p.colors))
    return errors


def palette_info(colors: list[str]) -> dict:
    """Facts the agent can check a draft palette with."""
    levels = [lightness(c) for c in colors]
    return {"lightness": dict(zip(colors, levels)), "spread": round(max(levels) - min(levels), 2),
            "warmth": palette_warmth(colors)}


# ---------------------------------------------------------------------------
# The rules' palettes (no Claude)
# ---------------------------------------------------------------------------

_NAMES = {
    "ar": [("درجات لونك", "نفس لونك بدرجات من الفاتح للغامق، هادي ومريح."),
           ("لونك مع ألوان محايدة", "لونك مع ألوان محايدة تخليه هادي وسهل يتنسق مع الأثاث."),
           ("لونك مع لون مكمّل", "لونك مع لون مكمّل خفيف يعطي الغرفة حياة بدون ما يزحمها.")],
    "en": [("Tone on tone", "Your colour from light to dark: calm and easy to live with."),
           ("With soft neutrals", "Your colour with neutrals that keep it calm and go with any furniture."),
           ("With a soft contrast", "Your colour with a soft opposite colour that livens the room without crowding it.")],
}


def _fill(colors: list[str], spare: list[str]) -> list[str]:
    out: list[str] = []
    for c in colors + spare:
        if c not in out:
            out.append(c)
    return out[:PALETTE_SIZE]


def rules_palettes(base: str, lang: Lang = "ar") -> list[Palette]:
    """Three palettes from colour rules: tone on tone, with neutrals, with a soft contrast."""
    base = base.upper()
    h, l, s = _hls(base)
    sh = shades(base)
    warm = palette_warmth([base]) >= 0.5
    light, mid, dark = (("#F4EFE6", "#DDD3C4", "#3E3226") if warm else ("#F2F4F3", "#D5D9D8", "#2F3438"))
    accent = _hex(h + 0.5, 0.48, min(s, 0.3))
    sets = [
        _fill([sh[0], sh[2], base, sh[4], sh[6]], sh),
        _fill([light, mid, base, sh[5], dark], sh),
        _fill([light, sh[1], base, accent, dark], sh),
    ]
    return [Palette(name=n, why=w, colors=light_to_dark(c)) for (n, w), c in zip(_NAMES[lang], sets)]


# ---------------------------------------------------------------------------
# Claude's tools (Anthropic format) and running them
# ---------------------------------------------------------------------------


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_HEX = {"type": "string", "pattern": HEX_COLOR_PATTERN}

TOOLS: list[dict] = [
    {
        "name": "shades",
        "description": "Seven shades of one #RRGGBB colour, light to dark (the colour itself is one of them).",
        "strict": True,
        "input_schema": _obj({"color": _HEX}),
    },
    {
        "name": "palette_info",
        "description": ("Facts about a draft palette: the lightness of each colour (0 dark, 1 light), the spread "
                        "between the lightest and darkest, and how warm it feels (0 cool, 1 warm). Use it to "
                        "check a palette before submitting."),
        "strict": True,
        "input_schema": _obj({"colors": {"type": "array", "items": _HEX}}),
    },
    {
        "name": "submit_palettes",
        "description": (f"Submit the final {PALETTES} palettes. Each has a short name, one short sentence on why "
                        f"it suits the colour, and exactly {PALETTE_SIZE} #RRGGBB colours that include the user's "
                        f"colour exactly. Fails with the reasons if a palette breaks a rule: fix and submit again."),
        "strict": True,
        "input_schema": _obj({"palettes": {"type": "array", "items": _obj({
            "name": {"type": "string"}, "why": {"type": "string"},
            "colors": {"type": "array", "items": _HEX}})}}),
    },
]


class PaletteTurn:
    """One suggestion request: the user's colour, and the palettes once they pass."""

    def __init__(self, base: str):
        self.base = base.upper()
        self.palettes: list[Palette] | None = None
        self.calls: list[str] = []


def run_tool(t: PaletteTurn, name: str, args: Any) -> tuple[str, bool]:
    """Run one tool call. Returns (JSON text for the model, is_error)."""
    t.calls.append(name)
    args = args or {}
    try:
        if name == "shades":
            out: dict = {"shades": shades(ShadesIn.model_validate(args).color)}
        elif name == "palette_info":
            colors = [ShadesIn(color=c).color.upper() for c in args.get("colors", [])]
            if not colors:
                return json.dumps({"error": "send at least one colour"}), True
            out = palette_info(colors)
        elif name == "submit_palettes":
            palettes = [Palette.model_validate(p) for p in args.get("palettes", [])]
            errors = check_palettes(palettes, t.base)
            if errors:
                return json.dumps({"error": "fix these and submit again", "problems": errors}, ensure_ascii=False), True
            t.palettes = palettes
            out = {"ok": True}
        else:
            return json.dumps({"error": f"unknown tool {name!r}"}), True
    except ValidationError as e:
        return json.dumps({"error": "invalid input", "details": e.errors(include_url=False)}, default=str), True
    return json.dumps(out, ensure_ascii=False), False
