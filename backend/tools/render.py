"""
render.py

Owner: Person 2 (Vision)
Purpose: Render tools: place products into the user's own photo (masks from layout), fallback render from the 3D scene, render-vs-layout check.
Reads (Room state): photos, items
Writes (Room state): renders (through the render node)

How it works
------------
1. Layout -> photo boxes. Each photo faces one wall (`photo.wall`) and was taken from the
   middle of the opposite wall. A simple pinhole camera (eye height, phone field of view)
   projects every placed item's 3D box into the photo. That box is the item's mask.
2. Guide image. The user's photo with one numbered box per item.
3. Paste. The real product photos are pasted into their boxes (flat items first, then far
   to near). This keeps every product exactly as it is in the catalog.
4. Refine. An image-editing model (Nano Banana 2 on fal.ai) gets the pasted image and the
   product photos, and only fixes light, shadows, edges and perspective. It is told not to
   change the furniture. (Asking it to draw the products itself gave look-alikes, not the
   real products.)
5. Check. A vision model (Gemini, free tier) compares the render with the guide: is each item
   there, in its box?
6. Offline fallback (no FAL_KEY, or the API fails): the pasted image from step 3.

Sizes and positions only come from the Room state (Solver) and the catalog. The models never
decide where something goes; they only draw it.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import math
import os
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

from backend.schemas.room import Item, RoomInfo, Wall

REPO_ROOT = Path(__file__).resolve().parents[2]
CATALOG_DIR = REPO_ROOT / "data" / "catalog"

CAMERA_HEIGHT_CM = 140      # phone held at chest height
CAMERA_FOV_DEG = 70         # typical phone main camera, across the long side of the photo
MIN_DEPTH_CM = 30           # closer than this to the camera: not in the photo
FLAT_CM = 5                 # rugs and prayer mats: drawn first, under everything
MAX_ITEMS_IN_PROMPT = 10    # image models accept a limited number of reference images

FAL_MODEL = os.environ.get("GHURFA_FAL_MODEL", "fal-ai/nano-banana-2/edit")
FAL_URL = "https://fal.run/{model}"
CHECK_MODEL = os.environ.get("GHURFA_CHECK_MODEL", "gemini-3.8-flash")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# One colour per box number in the guide image.
COLOURS = ["#E24B4A", "#378ADD", "#1D9E75", "#BA7517", "#7F77DD",
           "#D4537E", "#639922", "#D85A30", "#185FA5", "#5F5E5A"]


# ---------------------------------------------------------------------------
# 1. Layout -> boxes in the photo
# ---------------------------------------------------------------------------


@dataclass
class ItemBox:
    """Where one item lands in one photo, in pixels. depth_cm: distance from the camera."""

    index: int            # position in room.items
    item: Item
    box: tuple[int, int, int, int]   # x1, y1, x2, y2
    depth_cm: float


def _to_camera(x: float, y: float, wall: Wall, room: RoomInfo) -> tuple[float, float]:
    """Room point -> (lateral_cm, depth_cm) for a camera facing `wall`.

    lateral > 0 is the right side of the photo. Same left/right convention as detection.py:
    facing north the image left is west, facing east it is north, and so on.
    """
    W, L = room.width_cm, room.length_cm
    if wall == "north":
        return x - W / 2, L - y
    if wall == "south":
        return W / 2 - x, y
    if wall == "east":
        return y - L / 2, x
    return L / 2 - y, W - x          # west


def _corners(item: Item) -> list[tuple[float, float]]:
    """The item's footprint corners in room cm, after rotation."""
    hw, hd = item.w_cm / 2, item.d_cm / 2
    rad = math.radians(item.rotation_deg or 0)
    c, s = math.cos(rad), math.sin(rad)
    return [(item.x_cm + dx * c - dy * s, item.y_cm + dx * s + dy * c)
            for dx, dy in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd))]


def project_items(room: RoomInfo, items: list[Item], wall: Wall,
                  image_size: tuple[int, int]) -> list[ItemBox]:
    """Boxes of all placed items that show up in a photo of `wall`.

    Order = drawing order: flat items (rugs, prayer mats) first, then far to near.
    """
    w_px, h_px = image_size
    f = (max(w_px, h_px) / 2) / math.tan(math.radians(CAMERA_FOV_DEG) / 2)   # portrait or landscape
    out: list[ItemBox] = []
    for i, item in enumerate(items):
        if not item.is_placed:
            continue
        pts = []
        for x, y in _corners(item):
            lat, depth = _to_camera(x, y, wall, room)
            if depth < MIN_DEPTH_CM:
                continue
            for z in (0.0, item.h_cm):
                pts.append((w_px / 2 + f * lat / depth, h_px / 2 - f * (z - CAMERA_HEIGHT_CM) / depth))
        if not pts:
            continue
        x1 = max(0, int(min(p[0] for p in pts)))
        x2 = min(w_px, int(max(p[0] for p in pts)))
        y1 = max(0, int(min(p[1] for p in pts)))
        y2 = min(h_px, int(max(p[1] for p in pts)))
        if x2 - x1 < 4 or y2 - y1 < 4:      # outside the photo or too small to draw
            continue
        _, depth = _to_camera(item.x_cm, item.y_cm, wall, room)
        out.append(ItemBox(i, item, (x1, y1, x2, y2), depth))
    return sorted(out, key=lambda b: (b.item.h_cm > FLAT_CM, -b.depth_cm))


# ---------------------------------------------------------------------------
# 2. Catalog lookups (names and product photos)
# ---------------------------------------------------------------------------


def product_names() -> dict[str, str]:
    """product_id -> name, from the real catalog and the mock one."""
    names: dict[str, str] = {}
    for f in ("mock_products.csv", "products.csv"):
        p = CATALOG_DIR / f
        if p.exists():
            with open(p, encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    if row.get("product_id"):
                        names[row["product_id"]] = row.get("name") or row["product_id"]
    return names


def product_image(product_id: str) -> Image.Image | None:
    p = CATALOG_DIR / "images" / f"{product_id}.jpg"
    return Image.open(p).convert("RGB") if p.exists() else None


# ---------------------------------------------------------------------------
# 3. Guide image and prompt
# ---------------------------------------------------------------------------


def guide_image(photo: Image.Image, boxes: list[ItemBox]) -> Image.Image:
    """The photo with one numbered, coloured box per item."""
    img = photo.convert("RGB").copy()
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()
    for n, b in enumerate(boxes, start=1):
        colour = COLOURS[(n - 1) % len(COLOURS)]
        draw.rectangle(b.box, outline=colour, width=max(3, img.width // 200))
        draw.rectangle((b.box[0], b.box[1], b.box[0] + 28, b.box[1] + 20), fill=colour)
        draw.text((b.box[0] + 8, b.box[1] + 4), str(n), fill="white", font=font)
    return img


def render_prompt(boxes: list[ItemBox], names: dict[str, str]) -> str:
    """Prompt for the refine step: image 1 = pasted room, images 2+ = product photos, same order."""
    lines = [
        "Image 1 is a photo of a real room where furniture photos were pasted in. "
        "Images 2 onward are the original product photos, in the order listed below.",
        "Make image 1 look like a real photograph: fix the lighting, add natural contact shadows on "
        "the floor, clean the pasted edges and correct the perspective so each piece sits naturally in the room.",
        "Do NOT change the furniture itself: keep the exact shape, colour, material and details of each "
        "product, as in its product photo. Do not move, resize, replace or remove any piece.",
        "Do not change the walls, doors, windows, curtains, floor, ceiling or camera angle. Do not add anything.",
        "",
    ]
    for n, b in enumerate(boxes, start=1):
        name = names.get(b.item.product_id, b.item.category)
        lines.append(f"{n}. {b.item.category}: {name} "
                     f"({b.item.w_cm:.0f} x {b.item.d_cm:.0f} x {b.item.h_cm:.0f} cm)")
    return "\n".join(lines)


CHECK_PROMPT = (
    "Image 1 is a guide: a room photo with numbered boxes. Image 2 is a render that should show "
    "furniture inside those boxes. The list says what each box should hold.\n{listing}\n"
    'Answer only JSON: {{"items": [{{"n": 1, "present": true, "in_box": true}}, ...]}}'
)


# ---------------------------------------------------------------------------
# 4. Model calls (REST with httpx, no extra package)
# ---------------------------------------------------------------------------


def _part(img: Image.Image) -> dict:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=90)
    return {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}


def _gemini(model: str, parts: list[dict], api_key: str, want_image: bool) -> dict:
    import httpx

    body: dict = {"contents": [{"role": "user", "parts": parts}]}
    if want_image:
        body["generationConfig"] = {"responseModalities": ["TEXT", "IMAGE"]}
    r = httpx.post(GEMINI_URL.format(model=model), json=body, timeout=180,
                   headers={"x-goog-api-key": api_key})
    r.raise_for_status()
    return r.json()


def _data_uri(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def fal_render(pasted: Image.Image, refs: list[Image.Image | None], prompt: str, api_key: str) -> Image.Image:
    """Refine the pasted room with Nano Banana 2 on fal.ai. Raises if no image comes back."""
    import httpx

    images = [pasted] + [r for r in refs if r is not None]
    body = {"prompt": prompt, "image_urls": [_data_uri(i) for i in images[:14]],
            "num_images": 1, "output_format": "png", "resolution": "1K"}
    r = httpx.post(FAL_URL.format(model=FAL_MODEL), json=body, timeout=300,
                   headers={"Authorization": f"Key {api_key}"})
    r.raise_for_status()
    out = r.json().get("images") or []
    if not out:
        raise RuntimeError("image model returned no image")
    url = out[0]["url"]
    if url.startswith("data:"):
        data = base64.b64decode(url.split(",", 1)[1])
    else:
        data = httpx.get(url, timeout=120).content
    return Image.open(io.BytesIO(data)).convert("RGB")


def gemini_check(guide: Image.Image, render: Image.Image, boxes: list[ItemBox],
                 names: dict[str, str], api_key: str) -> tuple[bool, list[int]]:
    """(passed, missing box numbers). Passes when every item is present and in its box."""
    listing = "\n".join(f"{n}. {b.item.category}: {names.get(b.item.product_id, b.item.category)}"
                        for n, b in enumerate(boxes, start=1))
    data = _gemini(CHECK_MODEL, [{"text": CHECK_PROMPT.format(listing=listing)}, _part(guide), _part(render)],
                   api_key, want_image=False)
    text = "".join(p.get("text", "") for c in data.get("candidates", [])
                   for p in c.get("content", {}).get("parts", []))
    return parse_check(text, len(boxes))


def parse_check(text: str, n_items: int) -> tuple[bool, list[int]]:
    """Read the checker's JSON. Anything unreadable counts as a failed check."""
    try:
        start, end = text.index("{"), text.rindex("}") + 1
        found = {int(i["n"]): bool(i.get("present")) and bool(i.get("in_box"))
                 for i in json.loads(text[start:end]).get("items", [])}
    except (ValueError, KeyError, TypeError, AttributeError):
        return False, list(range(1, n_items + 1))
    missing = [n for n in range(1, n_items + 1) if not found.get(n, False)]
    return not missing, missing


# ---------------------------------------------------------------------------
# 5. Paste product photos into their boxes (step 3, and the offline fallback)
# ---------------------------------------------------------------------------


def _cutout(img: Image.Image, white: int = 235) -> Image.Image:
    """Product photo on white -> RGBA with the white background made transparent."""
    r, g, b = img.convert("RGB").split()
    is_white = [band.point(lambda v: 255 if v > white else 0) for band in (r, g, b)]
    all_white = ImageChops.darker(ImageChops.darker(is_white[0], is_white[1]), is_white[2])
    rgba = img.convert("RGBA")
    rgba.putalpha(ImageChops.invert(all_white))
    bbox = rgba.getbbox()
    return rgba.crop(bbox) if bbox else rgba


def composite_render(photo: Image.Image, boxes: list[ItemBox]) -> Image.Image:
    """Paste each product (or a labelled block if its photo is missing), far items first."""
    out = photo.convert("RGBA")
    for n, b in enumerate(boxes, start=1):
        x1, y1, x2, y2 = b.box
        bw, bh = x2 - x1, y2 - y1
        src = product_image(b.item.product_id)
        if src is None:   # no product photo yet: a see-through labelled block
            layer = Image.new("RGBA", out.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(layer)
            colour = COLOURS[(n - 1) % len(COLOURS)]
            d.rectangle(b.box, fill=colour + "66", outline=colour, width=3)
            d.text((x1 + 6, y1 + 6), b.item.category, fill="white", font=ImageFont.load_default())
            out = Image.alpha_composite(out, layer)
            continue
        cut = _cutout(src)
        scale = min(bw / cut.width, bh / cut.height)
        cut = cut.resize((max(1, int(cut.width * scale)), max(1, int(cut.height * scale))))
        out.paste(cut, (x1 + (bw - cut.width) // 2, y2 - cut.height), cut)   # bottom-aligned
    return out.convert("RGB")
