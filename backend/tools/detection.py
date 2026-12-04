"""
detection.py

Owner: Person 2 (Vision)
Purpose: Runs the trained detector on room photos and maps detections to walls with offsets and confidence.
Reads (Room state): room, photos
Writes (Room state): openings (through the room_scout node)

How a box in a photo becomes an opening
---------------------------------------
Every photo is taken from inside the room, facing one wall (`photo.wall`). v1 assumes the
wall fills the photo from left edge to right edge, unless the caller passes the wall's
left/right edge in pixels (`wall_left_px`, `wall_right_px`, e.g. from screen 2 later).
The box's left/right x is mapped linearly onto the wall length. No perspective correction
yet: good enough for a photo taken straight on; screen 2 lets the user drag to fix it.

Offsets follow docs/API.md "Coordinates": north/south walls from the west end,
east/west walls from the north end. Standing inside and facing a wall:

    facing north -> image left is west   -> offset = left
    facing east  -> image left is north  -> offset = left
    facing south -> image left is east   -> offset = wall - right
    facing west  -> image left is south  -> offset = wall - right
"""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from backend.schemas.room import Opening, OpeningKind, RoomInfo, Wall
from backend.tools.registry import tool

# Below this confidence an opening is kept but not trusted: we ask for another photo.
CONFIDENCE_THRESHOLD = 0.75
# Two detections of the same kind on the same wall are one opening if they overlap this much.
MERGE_OVERLAP = 0.5
# Openings narrower than this are noise (a light switch, a frame edge).
MIN_WIDTH_CM = 20

# YOLO class names -> our opening kinds. Extend when the dataset gets new names.
CLASS_TO_KIND: dict[str, OpeningKind] = {
    "door": "door",
    "window": "window",
    "ac": "ac",
    "air_conditioner": "ac",
    "air-conditioner": "ac",
    "split_ac": "ac",
}


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


class Detection(BaseModel):
    """One box from the detector, in pixels of the original photo."""

    kind: OpeningKind
    x1: float = Field(ge=0)
    y1: float = Field(ge=0)
    x2: float = Field(gt=0)
    y2: float = Field(gt=0)
    confidence: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _ordered(self) -> Detection:
        if self.x2 <= self.x1 or self.y2 <= self.y1:
            raise ValueError("box must have x2 > x1 and y2 > y1")
        return self


class PhotoDetections(BaseModel):
    """Everything the detector found in one photo."""

    photo_id: str
    wall: Wall
    image_width_px: float = Field(gt=0)
    detections: list[Detection] = Field(default_factory=list)
    # Where the wall starts and ends in the photo. None = the photo's edges.
    wall_left_px: float | None = Field(default=None, ge=0)
    wall_right_px: float | None = Field(default=None, gt=0)


class MapOpeningsIn(BaseModel):
    room: RoomInfo
    photos: list[PhotoDetections] = Field(min_length=1)


class MapOpeningsOut(BaseModel):
    openings: list[Opening]
    # Walls with at least one opening under CONFIDENCE_THRESHOLD: ask for another photo of these.
    unsure_walls: list[Wall]


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------


def box_to_wall_span(
    x1: float,
    x2: float,
    wall: Wall,
    wall_len_cm: float,
    image_width_px: float,
    wall_left_px: float | None = None,
    wall_right_px: float | None = None,
) -> tuple[float, float] | None:
    """Map a box's left/right pixels to (offset_cm, width_cm) on the wall.

    Returns None if the box lies outside the wall in the photo.
    """
    left_px = 0.0 if wall_left_px is None else wall_left_px
    right_px = image_width_px if wall_right_px is None else wall_right_px
    if right_px <= left_px:
        raise ValueError("wall_right_px must be greater than wall_left_px")

    # Clip the box to the visible wall, then scale pixels to cm.
    a, b = max(x1, left_px), min(x2, right_px)
    if b <= a:
        return None
    cm_per_px = wall_len_cm / (right_px - left_px)
    start = (a - left_px) * cm_per_px   # from the image-left end of the wall
    end = (b - left_px) * cm_per_px

    if wall in ("north", "east"):
        offset = start
    else:  # south, west: image left is the far end, so flip
        offset = wall_len_cm - end
    width = end - start
    offset = max(0.0, min(offset, wall_len_cm - width))
    return round(offset, 1), round(width, 1)


def overlap_ratio(a: Opening, b: Opening) -> float:
    """Overlap along the wall, as a share of the narrower opening."""
    lo = max(a.offset_cm, b.offset_cm)
    hi = min(a.offset_cm + a.width_cm, b.offset_cm + b.width_cm)
    if hi <= lo:
        return 0.0
    return (hi - lo) / min(a.width_cm, b.width_cm)


def merge_openings(openings: list[Opening]) -> list[Opening]:
    """Same kind, same wall, overlapping -> one opening: keep the most confident one."""
    kept: list[Opening] = []
    for o in sorted(openings, key=lambda o: o.confidence, reverse=True):
        if any(
            k.kind == o.kind and k.wall == o.wall and overlap_ratio(k, o) >= MERGE_OVERLAP
            for k in kept
        ):
            continue
        kept.append(o)
    return sorted(kept, key=lambda o: (o.wall, o.offset_cm))


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------


@tool(
    name="map_openings_to_walls",
    description=(
        "Turn detector boxes from room photos into openings (door, window, ac) on the "
        "room's walls, with offset and width in cm. Also lists walls where detection is unsure."
    ),
    input=MapOpeningsIn,
    output=MapOpeningsOut,
)
def map_openings_to_walls(args: MapOpeningsIn) -> MapOpeningsOut:
    found: list[Opening] = []
    for photo in args.photos:
        wall_len = args.room.wall_length(photo.wall)
        for d in photo.detections:
            span = box_to_wall_span(
                d.x1, d.x2, photo.wall, wall_len, photo.image_width_px,
                photo.wall_left_px, photo.wall_right_px,
            )
            if span is None or span[1] < MIN_WIDTH_CM:
                continue
            offset, width = span
            found.append(Opening(
                kind=d.kind, wall=photo.wall, offset_cm=offset, width_cm=width,
                confidence=round(d.confidence, 2), confirmed=False,
            ))

    openings = merge_openings(found)
    unsure = sorted({o.wall for o in openings if o.confidence < CONFIDENCE_THRESHOLD})
    return MapOpeningsOut(openings=openings, unsure_walls=unsure)


# ---------------------------------------------------------------------------
# The detector itself (YOLO). Loaded lazily so tests and the API run without torch.
# ---------------------------------------------------------------------------

class YoloDetector:
    """Wraps a fine-tuned Ultralytics YOLO model (weights from ml/vision/train_yolo.ipynb)."""

    def __init__(self, weights_path: str, min_confidence: float = 0.25) -> None:
        from ultralytics import YOLO  # heavy import: only when the detector is really used

        self.model = YOLO(weights_path)
        self.min_confidence = min_confidence

    def __call__(self, image_path: str, photo_id: str, wall: Wall) -> PhotoDetections:
        result = self.model(image_path, conf=self.min_confidence, verbose=False)[0]
        names = result.names
        dets: list[Detection] = []
        for box in result.boxes:
            kind = CLASS_TO_KIND.get(str(names[int(box.cls)]).lower())
            if kind is None:
                continue
            x1, y1, x2, y2 = (float(v) for v in box.xyxy[0])
            dets.append(Detection(kind=kind, x1=x1, y1=y1, x2=x2, y2=y2,
                                  confidence=float(box.conf)))
        width = float(result.orig_shape[1])
        return PhotoDetections(photo_id=photo_id, wall=wall, image_width_px=width, detections=dets)
