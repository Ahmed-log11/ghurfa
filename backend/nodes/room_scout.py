"""
room_scout.py

Owner: Person 2 (Vision)
Purpose: Room scout node: calls detection, applies the confidence rule (ask for another photo, max 3), emits events.
Reads (Room state): room, photos, openings (to keep the ones the user already confirmed)
Writes (Room state): openings

No LLM here: every position and size comes from the detector + map_openings_to_walls tool.

Detector: any callable `Photo -> PhotoDetections`. Tests pass a fake one. In the app the
default is the fine-tuned YOLO, with weights at $GHURFA_YOLO_WEIGHTS and uploaded photos
under $GHURFA_UPLOADS_DIR (default: data/uploads, so "/uploads/room_01/ph_1.jpg" ->
data/uploads/room_01/ph_1.jpg).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from backend.graph.events import STEP_TEXT_MAX, step
from backend.graph.state import GraphState, node_update
from backend.schemas.room import Opening, Photo, Wall
from backend.tools.detection import (
    CONFIDENCE_THRESHOLD,
    MERGE_OVERLAP,
    MapOpeningsOut,
    PhotoDetections,
    YoloDetector,
    overlap_ratio,
)
from backend.tools.registry import ToolInputError, registry

NODE = "room_scout"
LABEL = "Room scout"
MAX_RETRIES = 3        # tool-call retries
MAX_PHOTO_ASKS = 3     # docs/API.md: re-asking for photos stops after 3 tries

Detector = Callable[[Photo], PhotoDetections]

REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def fit(text: str) -> str:
    """Step text must be at most 140 characters."""
    text = " ".join(text.split())
    return text if len(text) <= STEP_TEXT_MAX else text[: STEP_TEXT_MAX - 1].rstrip() + "…"


def photo_path(photo: Photo) -> Path:
    uploads = Path(os.environ.get("GHURFA_UPLOADS_DIR", REPO_ROOT / "data" / "uploads"))
    rel = photo.url.lstrip("/")
    if rel.startswith("uploads/"):
        rel = rel[len("uploads/"):]
    return uploads / rel


def default_detector() -> Detector | None:
    """The real YOLO detector, or None if its weights are not there yet."""
    weights = os.environ.get("GHURFA_YOLO_WEIGHTS")
    if not weights or not Path(weights).is_file():
        return None
    try:
        yolo = YoloDetector(weights)
    except ImportError:  # ultralytics not installed
        return None
    return lambda photo: yolo(str(photo_path(photo)), photo.id, photo.wall)


def merge_with_confirmed(existing: list[Opening], detected: list[Opening]) -> list[Opening]:
    """Openings the user confirmed on screen 2 win. Unconfirmed old ones are replaced."""
    confirmed = [o for o in existing if o.confirmed]
    new = [
        d for d in detected
        if not any(
            c.kind == d.kind and c.wall == d.wall and overlap_ratio(c, d) >= MERGE_OVERLAP
            for c in confirmed
        )
    ]
    return sorted(confirmed + new, key=lambda o: (o.wall, o.offset_cm))


def unsure_walls(openings: list[Opening]) -> list[Wall]:
    return sorted({o.wall for o in openings if not o.confirmed and o.confidence < CONFIDENCE_THRESHOLD})


def photo_request(openings: list[Opening], asks_so_far: int) -> str | None:
    """The 'add a photo' message for POST /photos, or None when no more photos are needed.

    After MAX_PHOTO_ASKS asks we stop asking and let the user fix it on screen 2.
    """
    walls = unsure_walls(openings)
    if not walls:
        return None
    if asks_so_far >= MAX_PHOTO_ASKS:
        return "Please check the openings on the plan and drag them into place."
    return f"Please add a photo of the {_join(walls)} wall."


def _join(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def summary(openings: list[Opening]) -> str:
    """'Door on the south wall, window on the east wall.'"""
    if not openings:
        return "No doors or windows found in the photos."
    names = {"door": "door", "window": "window", "ac": "AC"}
    parts = [f"{names[o.kind]} on the {o.wall} wall" for o in openings]
    text = ", ".join(parts)
    return text[0].upper() + text[1:] + "."


# ---------------------------------------------------------------------------
# The node
# ---------------------------------------------------------------------------


def room_scout(state: GraphState, detector: Detector | None = None, photo_asks: int = 0) -> dict:
    """Reads: room, photos, openings. Writes: openings."""
    room = state["room"]

    if not room.photos:
        return node_update(NODE, room, events=[step(NODE, LABEL, "No room photos yet, skipping.")])

    detector = detector or default_detector()
    if detector is None:
        return node_update(NODE, room, events=[
            step(NODE, LABEL, "Detector not ready. Please mark doors and windows on the plan."),
        ])

    per_photo: list[PhotoDetections] = []
    for photo in room.photos:
        try:
            found = detector(photo)
        except Exception:  # one unreadable photo must not stop the others
            continue
        if photo.corners:  # screen 2 corners: map_openings_to_walls can use the real camera
            found = found.model_copy(update={"corners": photo.corners})
        per_photo.append(found)
    if not per_photo:
        return node_update(NODE, room, events=[step(NODE, LABEL, "Could not read the photos.")])

    result: MapOpeningsOut | None = None
    for _ in range(MAX_RETRIES):
        try:
            result = registry.call(
                "map_openings_to_walls",
                {"room": room.room.model_dump(), "photos": [p.model_dump() for p in per_photo]},
            )
            break
        except ToolInputError:
            continue
    if result is None:
        return node_update(NODE, room, events=[step(NODE, LABEL, "Could not place the openings.")])

    openings = merge_with_confirmed(room.openings, result.openings)
    events = [step(NODE, LABEL, fit(summary(openings)))]
    ask = photo_request(openings, photo_asks)
    if ask:
        events.append(step(NODE, LABEL, fit(ask)))
    return node_update(NODE, room, events=events, openings=openings)
