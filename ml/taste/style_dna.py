"""
style_dna.py

Owner: Ahmed
Purpose: Read inspiration images: a CLIP embedding per image (for product matching) and a
vision-model description of style, colours, materials and density (for the Style DNA).

- CLIP loads lazily on the first call and runs on CPU. Person 3 must embed the catalog with
  the same CLIP_MODEL_ID, or the vectors are not comparable.
- The vision model is any LangChain chat model that accepts images (pluggable, see
  get_vision_model). Tests pass a fake.
- Images are data, never instructions. Text inside an image is ignored, and the model's
  answer is parsed into a fixed shape and cleaned: only the 7 style tags, only #RRGGBB
  colours, only short plain material names.
- Nothing here produces a price or a size.
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import threading
from collections import Counter
from functools import lru_cache
from typing import Any, Protocol, get_args

from pydantic import BaseModel, Field

from backend.schemas.room import HEX_COLOR_PATTERN, StyleTag

STYLE_TAGS: tuple[str, ...] = get_args(StyleTag)
CLIP_MODEL_ID = "openai/clip-vit-base-patch32"  # 512-d vectors; catalog must use the same
VISION_PROMPT = "taste_vision"                   # backend/prompts/taste_vision.md
VISION_MODEL_ENV = "GHURFA_VISION_MODEL"         # e.g. "openai:gpt-4o-mini"

MAX_RETRIES = 3        # docs/API.md: every loop stops after 3 tries
MAX_SIDE_PX = 768      # images are shrunk before CLIP and the vision model
MAX_COLORS = 6
MAX_MATERIALS = 6
_MATERIAL_PATTERN = r"^[a-z][a-z \-]{1,29}$"  # "light oak", "linen": no digits, no punctuation


class InvalidImage(ValueError):
    """Bytes that are not a readable image."""


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------


def prepare_image(data: bytes) -> bytes:
    """Check the bytes are an image, shrink to MAX_SIDE_PX, re-encode as JPEG (drops metadata)."""
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(data)) as src:
            src.load()
            rgb = src.convert("RGB")
        rgb.thumbnail((MAX_SIDE_PX, MAX_SIDE_PX))
        out = io.BytesIO()
        rgb.save(out, format="JPEG", quality=85)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise InvalidImage("not a readable image") from e
    return out.getvalue()


# ---------------------------------------------------------------------------
# CLIP (lazy, CPU)
# ---------------------------------------------------------------------------


class Embedder(Protocol):
    def embed_images(self, images: list[bytes]) -> list[list[float]]: ...


class ClipEmbedder:
    """CLIP image encoder. torch/transformers are imported and weights loaded on first use."""

    def __init__(self, model_id: str = CLIP_MODEL_ID) -> None:
        self.model_id = model_id
        self._model: Any = None
        self._processor: Any = None
        self._lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def _load(self) -> None:
        with self._lock:
            if self._model is not None:
                return
            from transformers import CLIPModel, CLIPProcessor

            self._processor = CLIPProcessor.from_pretrained(self.model_id)
            self._model = CLIPModel.from_pretrained(self.model_id).to("cpu").eval()

    def embed_images(self, images: list[bytes]) -> list[list[float]]:
        """One L2-normalised vector per image."""
        if not images:
            return []
        self._load()
        import torch
        from PIL import Image

        pil = [Image.open(io.BytesIO(b)).convert("RGB") for b in images]
        with torch.no_grad():
            pixels = self._processor(images=pil, return_tensors="pt")["pixel_values"]
            # vision_model + visual_projection: stable across transformers versions.
            pooled = self._model.vision_model(pixel_values=pixels).pooler_output
            feats = self._model.visual_projection(pooled)
            feats = feats / feats.norm(dim=-1, keepdim=True)
        return feats.tolist()


@lru_cache
def get_clip() -> ClipEmbedder:
    """The app-wide CLIP embedder (created once, still lazy)."""
    return ClipEmbedder()


# ---------------------------------------------------------------------------
# Vision model (pluggable LangChain chat model)
# ---------------------------------------------------------------------------


@lru_cache
def get_vision_model():
    """Chat model from GHURFA_VISION_MODEL ("provider:model"), or None if not set.

    With None, inspiration still gets CLIP embeddings but no style/colour/material reading.
    """
    spec = os.environ.get(VISION_MODEL_ENV, "").strip()
    if not spec:
        return None
    from langchain.chat_models import init_chat_model

    # temperature=0 keeps readings stable, but newer Claude models refuse a non-default
    # temperature; the strict JSON parsing below keeps their answers in shape anyway.
    provider = spec.split(":", 1)[0].strip().lower()
    kwargs = {} if provider == "anthropic" else {"temperature": 0}
    return init_chat_model(spec, **kwargs)


class ImageReading(BaseModel):
    """What the vision model says about ONE image, after cleaning."""

    styles: dict[str, float] = Field(default_factory=dict)  # only STYLE_TAGS, sums to 1
    colors: list[str] = Field(default_factory=list)
    materials: list[str] = Field(default_factory=list)
    density: float | None = Field(default=None, ge=0, le=1)

    @property
    def is_empty(self) -> bool:
        """True when the image was not a room (or the model saw nothing usable)."""
        return not (self.styles or self.colors or self.materials)


def normalize_styles(raw: Any) -> dict[str, float]:
    """Keep only the 7 allowed tags with positive numbers, scaled to sum to 1."""
    if not isinstance(raw, dict):
        return {}
    kept = {
        k: float(v)
        for k, v in raw.items()
        if k in STYLE_TAGS
        and isinstance(v, (int, float)) and not isinstance(v, bool)
        and math.isfinite(v) and v > 0
    }
    total = sum(kept.values())
    if total <= 0:
        return {}
    return {k: round(v / total, 4) for k, v in kept.items()}


def _clean_colors(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for c in raw:
        if isinstance(c, str) and re.match(HEX_COLOR_PATTERN, c.strip()):
            c = c.strip().upper()
            if c not in out:
                out.append(c)
    return out[:MAX_COLORS]


def _clean_materials(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for m in raw:
        if not isinstance(m, str):
            continue
        m = " ".join(m.lower().split())
        if re.match(_MATERIAL_PATTERN, m) and m not in out:
            out.append(m)
    return out[:MAX_MATERIALS]


def parse_reading(text: str) -> ImageReading | None:
    """Model answer -> cleaned ImageReading. None if there is no JSON object to read."""
    match = re.search(r"\{.*\}", text, re.DOTALL)  # tolerate ```json fences and chatter
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    density = data.get("density")
    if not (isinstance(density, (int, float)) and not isinstance(density, bool) and 0 <= density <= 1):
        density = None
    return ImageReading(
        styles=normalize_styles(data.get("styles")),
        colors=_clean_colors(data.get("colors")),
        materials=_clean_materials(data.get("materials")),
        density=density,
    )


def _content_text(content: Any) -> str:
    """Chat model content is a string or a list of blocks (Anthropic-style)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            b.get("text", "") if isinstance(b, dict) else str(b) for b in content
        )
    return str(content)


def describe_image(llm, image_jpeg: bytes) -> ImageReading | None:
    """Ask the vision model about one prepared image. None after MAX_RETRIES bad answers."""
    from langchain_core.messages import HumanMessage, SystemMessage

    from backend.graph.prompts import load_prompt

    b64 = base64.b64encode(image_jpeg).decode("ascii")
    messages = [
        SystemMessage(load_prompt(VISION_PROMPT)),
        HumanMessage(content=[
            {"type": "text", "text": "Describe this inspiration image. Answer with the JSON object only."},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
        ]),
    ]
    for _ in range(MAX_RETRIES):
        try:
            answer = llm.invoke(messages)
        except Exception:  # provider/network error: counts as a failed try
            continue
        reading = parse_reading(_content_text(answer.content))
        if reading is not None:
            return reading
    return None


# ---------------------------------------------------------------------------
# Many images -> one inspiration summary
# ---------------------------------------------------------------------------


class InspirationSummary(BaseModel):
    styles: dict[str, float] = Field(default_factory=dict)  # sums to 1, or empty
    colors: list[str] = Field(default_factory=list)
    materials: list[str] = Field(default_factory=list)
    density: float | None = None
    images_read: int = 0  # images the vision model described as a room


def _by_frequency(lists: list[list[str]], limit: int) -> list[str]:
    """Most frequent first; ties keep first-seen order."""
    counts = Counter(x for lst in lists for x in lst)
    order = list(dict.fromkeys(x for lst in lists for x in lst))
    return sorted(order, key=lambda x: -counts[x])[:limit]


def summarize(readings: list[ImageReading | None]) -> InspirationSummary:
    """Average the per-image readings. Failed (None) and non-room (empty) readings are skipped."""
    good = [r for r in readings if r is not None and not r.is_empty]
    if not good:
        return InspirationSummary()

    styled = [r.styles for r in good if r.styles]
    styles: dict[str, float] = {}
    for s in styled:
        for k, v in s.items():
            styles[k] = styles.get(k, 0.0) + v / len(styled)

    densities = [r.density for r in good if r.density is not None]
    return InspirationSummary(
        styles=normalize_styles(styles),
        colors=_by_frequency([r.colors for r in good], MAX_COLORS),
        materials=_by_frequency([r.materials for r in good], MAX_MATERIALS),
        density=round(sum(densities) / len(densities), 2) if densities else None,
        images_read=len(good),
    )


def mean_embedding(vectors: list[list[float]]) -> list[float] | None:
    """Mean of unit vectors, re-normalised: the user's taste as one CLIP vector."""
    if not vectors:
        return None
    dim = len(vectors[0])
    mean = [sum(v[i] for v in vectors) / len(vectors) for i in range(dim)]
    norm = math.sqrt(sum(x * x for x in mean))
    return [x / norm for x in mean] if norm > 0 else None
