"""
render.py

Owner: Person 2 (Vision)
Purpose: Render tools: place products into the user's own photo (masks from layout), fallback render from the 3D scene, render-vs-layout check.
Reads (Room state): photos, items
Writes (Room state): renders (through the render node)

How it works
------------
1. Layout -> photo boxes. Each photo faces one wall (`photo.wall`). A pinhole camera projects
   every placed item's 3D box into the photo. That box is the item's mask.
   The camera: if the user tapped the wall's 4 corners on screen 2 (`photo.corners`), it is
   worked out from them (where the phone stood, where it pointed, its lens), so items land at
   their real size against the real wall. Without corners it is a guess: middle of the
   opposite wall, eye height, a typical phone lens.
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

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont

from backend.schemas.room import Item, RoomInfo, Wall

REPO_ROOT = Path(__file__).resolve().parents[2]
CATALOG_DIR = REPO_ROOT / "data" / "catalog"

CAMERA_HEIGHT_CM = 140      # phone held at chest height
CAMERA_FOV_DEG = 70         # typical phone main camera, across the long side of the photo
MIN_DEPTH_CM = 30           # closer than this to the camera: not in the photo
# A piece standing where the photographer stood (the phone is over its footprint, or within this margin of
# it) cannot be in this photo: it is left out of it. (The 3D still shows it: it is in the room, just not in
# front of this camera.) A big piece in front of the camera stays, however much of the photo it covers:
# a bed seen from its foot, with its nightstands either side, must show with them.
PHOTOGRAPHER_MARGIN_CM = 20.0
# A tall piece (a wardrobe) this close to the phone stands right beside the photographer: in a real photo the
# photographer steps in front of it, so it is left out (drawn, it was a wood panel over half the photo).
BESIDE_PHOTOGRAPHER_CM = 100.0
TALL_CM = 120.0
# Any piece the phone stands in or right against (part of it behind the lens, or nearer than this) is drawn
# huge across the photo: the image model took it for an empty grid square and painted the whole wall grey.
TOO_CLOSE_CM = 60.0
WALL_TOUCH_CM = 10.0        # a piece's back this close to a wall stands against it
LENS_TIE_PX = 0.5           # wall corners: a gentle pull towards the typical lens, only wins a tie
CAMERA_MARGIN_CM = 60       # wall corners: the phone may stand a little outside the room (a doorway)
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
    base_cm: float = 0.0   # how high it stands: a table lamp on a nightstand stands at the nightstand's height
    facing: str = ""       # which way it faces in this photo, in words (facing()); set by the render node


# The wall a photo faces, as the camera sees it: its left end on the floor, the direction from
# left to right, and the direction from the wall into the room (all in room cm, seen from above).
# Same left/right convention as detection.py: facing north the image left is west, and so on.
def _wall_frame(wall: Wall, room: RoomInfo) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    W, L = room.width_cm, room.length_cm
    left, right, inward = {
        "north": ((0, 0), (1, 0), (0, 1)),
        "south": ((W, L), (-1, 0), (0, -1)),
        "east": ((W, 0), (0, 1), (-1, 0)),
        "west": ((0, L), (0, -1), (1, 0)),
    }[wall]
    return (np.array([*left, 0.0]), np.array([*right, 0.0]), np.array([*inward, 0.0]))


@dataclass
class Camera:
    """A pinhole camera. Room point P (cm) -> camera space R @ P + T (x right, y down, z forward),
    then pixels: u = cx + f * x / z, v = cy + f * y / z."""

    R: np.ndarray
    T: np.ndarray
    f: float
    cx: float
    cy: float

    def project(self, P: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Room points (N, 3) -> (u, v, depth). depth = distance in front of the camera, in cm."""
        X = np.asarray(P, float) @ self.R.T + self.T
        z = np.maximum(X[:, 2], 1e-6)
        return self.cx + self.f * X[:, 0] / z, self.cy + self.f * X[:, 1] / z, X[:, 2]


def camera_json(cam: Camera, size: tuple[int, int]) -> dict:
    """The camera as plain numbers (for the walk-around 3D on screen 6, which paints the realistic photo
    back onto the 3D from this camera): R and T as in Camera, the lens f and centre cx, cy in pixels of
    a photo of `size`."""
    return {"R": cam.R.tolist(), "T": cam.T.tolist(), "f": float(cam.f), "cx": float(cam.cx),
            "cy": float(cam.cy), "width": int(size[0]), "height": int(size[1])}


def guessed_camera(wall: Wall, room: RoomInfo, size: tuple[int, int]) -> Camera:
    """No corners: the phone at the middle of the opposite wall, eye height, typical lens, level."""
    left, right, inward = _wall_frame(wall, room)
    across = room.wall_length(wall)
    deep = room.length_cm if wall in ("north", "south") else room.width_cm
    centre = left + right * across / 2 + inward * deep          # middle of the opposite wall, on the floor
    down = np.array([0.0, 0.0, -1.0])
    R = np.stack([right, down, -inward])                          # rows: camera x, y, z in room space
    T = -R @ (centre + np.array([0.0, 0.0, CAMERA_HEIGHT_CM]))
    f = (max(size) / 2) / math.tan(math.radians(CAMERA_FOV_DEG) / 2)
    return Camera(R, T, f, size[0] / 2, size[1] / 2)


def _homography(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """3x3 matrix taking the 4 points src (x, y) to dst (u, v)."""
    rows = []
    for (x, y), (u, v) in zip(src, dst):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y, -u])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y, -v])
    return np.linalg.svd(np.array(rows, float))[2][-1].reshape(3, 3)


def _pose(H: np.ndarray, f: float, cx: float, cy: float) -> tuple[np.ndarray, np.ndarray]:
    """For a lens f: the camera's turn (wall -> camera) and the wall's left-bottom corner in camera space."""
    M = np.stack([(H[0] - cx * H[2]) / f, (H[1] - cy * H[2]) / f, H[2]])
    scale = 2 / (np.linalg.norm(M[:, 0]) + np.linalg.norm(M[:, 1]))
    if M[2, 2] * scale < 0:                                          # the wall must be in front of the camera
        scale = -scale
    r1, r2, t = M[:, 0] * scale, M[:, 1] * scale, M[:, 2] * scale
    U, _, Vt = np.linalg.svd(np.stack([r1, r2, np.cross(r1, r2)], axis=1))
    return U @ Vt, t                                                 # nearest true rotation


def _refine(cam: Camera, P: np.ndarray, taps: np.ndarray, f_guess: float, keep_lens: bool = False) -> Camera:
    """Nudge the camera (turn, position, lens) until the corners land as close to the taps as possible.
    keep_lens: only turn and move it; the lens stays cam.f."""
    from scipy.optimize import least_squares
    from scipy.spatial.transform import Rotation

    eye0 = -cam.R.T @ cam.T

    def build(x: np.ndarray) -> Camera:
        R = Rotation.from_rotvec(x[:3]).as_matrix() @ cam.R
        return Camera(R, -R @ x[3:6], float(f_guess * np.exp(x[6])), cam.cx, cam.cy)

    def residuals(x: np.ndarray) -> np.ndarray:
        u, v, _ = build(x).project(P)
        lens = LENS_TIE_PX * x[6]                                   # small pull towards a typical lens
        return np.concatenate([u - taps[:, 0], v - taps[:, 1], [lens]])

    x0 = np.concatenate([np.zeros(3), eye0, [math.log(cam.f / f_guess)]])
    if keep_lens:
        lens = x0[6]
        fit = least_squares(lambda x: residuals(np.append(x, lens))[:-1], x0[:6])
        return build(np.append(fit.x, lens))
    fit = least_squares(residuals, x0, bounds=([-np.inf] * 6 + [math.log(0.5)], [np.inf] * 6 + [math.log(2)]))
    return build(fit.x)


def camera_from_corners(corners: list[tuple[float, float]], wall: Wall, room: RoomInfo,
                        size: tuple[int, int]) -> Camera | None:
    """The real camera, from the wall's 4 corners in the photo. None if they do not make sense.

    corners: top-left, top-right, bottom-right, bottom-left of the wall, in pixels.
    The wall is a rectangle of known size (wall length x room height), so its 4 corners fix
    where the phone stood and where it pointed. For the lens, many lens sizes are tried and the
    one that puts the wall's corners back exactly where they were tapped wins (a typical phone
    lens wins a tie, e.g. when the photo looks straight at the wall).
    """
    across, high = room.wall_length(wall), room.height_cm
    wall_pts = np.array([(0, high), (across, high), (across, 0), (0, 0)], float)   # (along, up) in cm
    img_pts = np.array(corners, float)
    if img_pts.shape != (4, 2) or not np.isfinite(img_pts).all():
        return None
    cx, cy = size[0] / 2, size[1] / 2
    H = _homography(wall_pts, img_pts)
    if abs(H[2, 2]) < 1e-12:
        return None
    H = H / H[2, 2]

    left, right, inward = _wall_frame(wall, room)
    up = np.array([0.0, 0.0, 1.0])
    to_room = np.stack([right, up, inward])                          # wall axes -> room axes
    corners3d = left + np.outer(wall_pts[:, 0], right) + np.outer(wall_pts[:, 1], up)
    f_guess = (max(size) / 2) / math.tan(math.radians(CAMERA_FOV_DEG) / 2)

    # this tries lenses from twice as wide to twice as narrow as a typical phone
    best = None
    for f in f_guess * np.exp(np.linspace(math.log(0.5), math.log(2), 61)):
        Rc, t = _pose(H, f, cx, cy)
        R = Rc @ to_room
        cam = Camera(R, t - R @ left, float(f), cx, cy)
        u, v, depth = cam.project(corners3d)
        if (depth <= 0).any():
            continue
        error = np.hypot(u - img_pts[:, 0], v - img_pts[:, 1]).max()
        score = error + LENS_TIE_PX * abs(math.log(f / f_guess))
        if best is None or score < best[0]:
            best = (score, error, cam)
    if best is None:
        return None
    def fits(cam: Camera) -> bool:
        """The corners come back where they were tapped, and the phone stands inside the room,
        in front of the wall."""
        u, v, depth = cam.project(corners3d)
        error = np.hypot(u - img_pts[:, 0], v - img_pts[:, 1]).max()
        eye = -cam.R.T @ cam.T
        inside = (-CAMERA_MARGIN_CM <= eye[0] <= room.width_cm + CAMERA_MARGIN_CM
                  and -CAMERA_MARGIN_CM <= eye[1] <= room.length_cm + CAMERA_MARGIN_CM and 0 < eye[2] < room.height_cm)
        return not (depth <= 0).any() and error <= 0.03 * max(size) and (eye - left) @ inward > 0 and inside

    cam = _refine(best[2], corners3d, img_pts, f_guess)
    if fits(cam):
        return cam

    # this handles a photo that looks almost straight at the wall: then many lenses fit the corners
    # equally well (a wide lens close up looks like a narrow lens far away), so the corners alone
    # cannot tell. The room can: the phone must stand inside it. Of the lenses that fit and keep the
    # phone in the room, the one nearest a typical phone lens wins. (Estate photos are often taken
    # with a wide lens from the back of the room.)
    found = []
    for f in f_guess * np.exp(np.linspace(math.log(0.4), math.log(2), 41)):
        Rc, t = _pose(H, f, cx, cy)
        R = Rc @ to_room
        cam = _refine(Camera(R, t - R @ left, float(f), cx, cy), corners3d, img_pts, f_guess, keep_lens=True)
        if fits(cam):
            found.append((abs(math.log(f / f_guess)), cam))
    return min(found, key=lambda x: x[0])[1] if found else None


def camera(wall: Wall, room: RoomInfo, size: tuple[int, int],
           corners: list[tuple[float, float]] | None = None) -> Camera:
    """The photo's camera: from the tapped corners when they make sense, else the guess."""
    found = camera_from_corners(corners, wall, room, size) if corners else None
    return found or guessed_camera(wall, room, size)


def _corners(item: Item) -> list[tuple[float, float]]:
    """The item's footprint corners in room cm, after rotation."""
    hw, hd = item.w_cm / 2, item.d_cm / 2
    rad = math.radians(item.rotation_deg or 0)
    c, s = math.cos(rad), math.sin(rad)
    return [(item.x_cm + dx * c - dy * s, item.y_cm + dx * s + dy * c)
            for dx, dy in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd))]


def stand_heights(room: RoomInfo, items: list[Item]) -> list[float]:
    """How high each item stands, in cm: the height of the nightstand / desk / table a table lamp or small
    decor piece stands on (the solver's own test, backend/tools/solver/rules.py), else 0 (the floor)."""
    from backend.tools.solver.rules import Ctx, layout_from_room, surfaces_in_use   # here: keeps render light

    d = {"room": {"type": room.type, "width_cm": room.width_cm, "length_cm": room.length_cm},
         "items": [it.model_dump() for it in items], "openings": []}
    out = [0.0] * len(items)
    for i, host in surfaces_in_use(Ctx(d), layout_from_room(d)).items():
        out[i] = items[host].h_cm
    return out


def _at_photographer(cam: Camera, item: Item) -> bool:
    """The phone (seen from above) is over the item's footprint, or within PHOTOGRAPHER_MARGIN_CM of it."""
    eye = -cam.R.T @ cam.T
    rad = math.radians(item.rotation_deg or 0)
    dx, dy = eye[0] - item.x_cm, eye[1] - item.y_cm
    along, across = dx * math.cos(rad) + dy * math.sin(rad), -dx * math.sin(rad) + dy * math.cos(rad)
    return (abs(along) <= item.w_cm / 2 + PHOTOGRAPHER_MARGIN_CM
            and abs(across) <= item.d_cm / 2 + PHOTOGRAPHER_MARGIN_CM)


def beside_photographer(cam: Camera, item: Item, base_cm: float = 0.0) -> bool:
    """Not in this photo: a piece partly behind the lens or nearer than TOO_CLOSE_CM, or a tall one nearer than
    BESIDE_PHOTOGRAPHER_CM. Never the bed or a rug: the bed is the room's main piece (its foot often comes close
    to the phone in the view of its headboard wall, and leaving it out left two nightstands with no bed), and
    a rug lies flat under it; only _at_photographer leaves those out."""
    if item.h_cm <= FLAT_CM or item.category == "bed":
        return False
    P = np.array([(x, y, z) for x, y in _corners(item) for z in (base_cm, base_cm + item.h_cm)])
    _, _, depth = cam.project(P)
    seen = depth[depth >= MIN_DEPTH_CM]
    if seen.size == 0:
        return False                          # all of it behind the phone: project_items leaves it out anyway
    if seen.size < depth.size or float(seen.min()) < TOO_CLOSE_CM:
        return True
    return item.h_cm >= TALL_CM and float(seen.min()) < BESIDE_PHOTOGRAPHER_CM


def left_out(room: RoomInfo, items: list[Item], wall: Wall, image_size: tuple[int, int],
             corners: list[tuple[float, float]] | None = None) -> list[int]:
    """Indexes (in items) of placed pieces a photo of `wall` leaves out because they stand where the
    photographer is or right beside them. Saved with the render, so its product dots and the walk-inside 3D
    skip them too."""
    cam = camera(wall, room, image_size, corners)
    base = stand_heights(room, items)
    return [i for i, it in enumerate(items)
            if it.is_placed and (_at_photographer(cam, it) or beside_photographer(cam, it, base[i]))]


def against_wall(item: Item, room: RoomInfo) -> bool:
    """The piece's back (a bed's headboard, a wardrobe's back) is within WALL_TOUCH_CM of one wall."""
    back = _corners(item)[:2]                 # the two corners on its back side (-y in its own frame)
    for coord, wall_at in ((0, 0.0), (0, room.width_cm), (1, 0.0), (1, room.length_cm)):
        if all(abs(c[coord] - wall_at) <= WALL_TOUCH_CM for c in back):
            return True
    return False


def project_items(room: RoomInfo, items: list[Item], wall: Wall, image_size: tuple[int, int],
                  corners: list[tuple[float, float]] | None = None) -> list[ItemBox]:
    """Boxes of all placed items that show up in a photo of `wall`.

    corners: the wall's 4 corners in the photo (photo.corners), or None to guess the camera.
    Order = drawing order: flat items (rugs, prayer mats) first, then far to near.
    """
    w_px, h_px = image_size
    cam = camera(wall, room, image_size, corners)
    base = stand_heights(room, items)
    out: list[ItemBox] = []
    for i, item in enumerate(items):
        if not item.is_placed:
            continue
        P = np.array([(x, y, z) for x, y in _corners(item) for z in (base[i], base[i] + item.h_cm)])
        u, v, depth = cam.project(P)
        seen = depth >= MIN_DEPTH_CM
        if not seen.any():
            continue
        x1 = max(0, int(u[seen].min()))
        x2 = min(w_px, int(u[seen].max()))
        y1 = max(0, int(v[seen].min()))
        y2 = min(h_px, int(v[seen].max()))
        if x2 - x1 < 4 or y2 - y1 < 4:      # outside the photo or too small to draw
            continue
        _, _, centre = cam.project(np.array([[item.x_cm, item.y_cm, 0.0]]))
        if _at_photographer(cam, item) or beside_photographer(cam, item, base[i]):
            continue                         # where the photographer stood, or right beside them: not in this photo
        out.append(ItemBox(i, item, (x1, y1, x2, y2), float(centre[0]), base[i]))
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


def front_image(product_id: str) -> Image.Image | None:
    """The straight front photo of a product, for pasting. The camera sees furniture from the front,
    so an angled photo would paste too wide and hide what stands next to it.
    Uses the "box" photo picked in ml/vision/product_to_3d.py; else the main photo."""
    from ml.vision.product_to_3d import chosen_photos   # here, not at the top: keeps the two modules apart

    try:
        photos = chosen_photos(product_id)
        if photos and photos["box"].exists():
            return Image.open(photos["box"]).convert("RGB")
    except Exception:          # Gemini down, odd file...: the main photo is still fine
        pass
    return product_image(product_id)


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


def _where(box: tuple[int, int, int, int], size: tuple[int, int]) -> str:
    """Where a box sits in the photo, in words: "left", "centre-right", ... (by the box's middle)."""
    x = (box[0] + box[2]) / 2 / size[0]
    return ["far left", "left", "centre", "right", "far right"][min(4, int(x * 5))]


def facing(cam: "Camera", item: Item, base_cm: float = 0.0, room: RoomInfo | None = None) -> str:
    """Which way a piece faces in the photo, in words, from its rotation and the camera.
    The front of a piece (a bed's foot, a wardrobe's doors) is +y in its own frame, turned by rotation_deg:
    we move 60 cm from its middle towards its front and see where that point goes in the photo."""
    if item.category in ("rug", "lighting", "decor"):   # round or flat: which way they face does not show
        return ""
    rad = math.radians(item.rotation_deg or 0)
    fx, fy = -math.sin(rad), math.cos(rad)
    z = base_cm + item.h_cm / 2
    u, _, d = cam.project(np.array([[item.x_cm, item.y_cm, z],
                                    [item.x_cm + fx * 60, item.y_cm + fy * 60, z]]))
    closer = d[0] - d[1]                  # how much nearer the camera its front is (cm, of 60)
    if closer > 42:                       # within 45 degrees of facing the camera
        side, head = "its front faces the camera", "headboard at the far end"
    elif closer < -42:
        side, head = "seen from its back", "headboard nearest the camera"
    elif u[1] > u[0]:
        side, head = "seen from its side, its front points to the right of the photo", "headboard on the left"
    else:
        side, head = "seen from its side, its front points to the left of the photo", "headboard on the right"
    words = f"{side}, {head}" if item.category == "bed" else side
    if room is not None and against_wall(item, room):
        words += (", its headboard flat against the wall, touching it" if item.category == "bed" else
                  ", its back flat against the wall it stands by, touching it with no gap (never out in the room)")
    return words


# A bed from the store often comes as a bare frame and mattress (or a 3D model of one): in the photo it is
# made, so the room looks lived in. Bedding only: the frame keeps its shape, size and place.
# The same bedding in every wall's photo, so the 360 views show one room, not a new bed each time.
BED_MADE = ("Every bed is neatly made with this exact bedding: a soft light grey "
            "duvet over the mattress, folded back a little at the top, and four pillows against the headboard, "
            "two white in front of two light grey. Keep the bed frame, its colour, size and place exactly.")


# Curtains are the image model's job (drawn flat in the photo they looked fake): the same on every wall and in
# the 3D (RoomView3D.tsx Curtains): a thin rod just above the window, two panels to the floor at its sides.
CURTAINS = ("Add curtains to every window you can see: a thin curtain rod about 15 cm above the top of the "
            "window, a little wider than it, and exactly two floor-length panels of light linen (off-white) "
            "hanging from it, one gathered at each side of the window with soft natural folds, leaving the "
            "glass open. No other curtains anywhere.")


def render_prompt(boxes: list[ItemBox], names: dict[str, str], size: tuple[int, int] | None = None,
                  missing: list[int] | None = None, facings: list[str] | None = None,
                  photo_of: list[int | None] | None = None) -> str:
    """Prompt for the refine step: image 1 = pasted room, then the product photos that were sent.

    size: the photo's size, so each piece gets its place in words ("left", "centre"...).
    missing: piece numbers the check did not find in the last try; the retry is told to fix them.
    facings: which way each piece faces (facing()), so the image model does not turn it.
    photo_of: for each piece, the number of the image that is its product photo, or None (no photo sent:
    the piece is already drawn from its real 3D model in image 1). None = every piece has one, in order.
    """
    lines = [
        "Image 1 is a photo of a real room where furniture was put in (pasted product photos or rough "
        "renders of 3D models). The other images are product photos, as numbered in the list below. "
        "Use them ONLY for colour, fabric and material: their camera angle is a studio angle, never copy it.",
        "Make image 1 look like a real photograph: fix the lighting, add natural contact shadows on "
        "the floor, clean the edges and remove any speckles so each piece sits naturally in the room. "
        "Make each product's colour, fabric and material match its product photo exactly.",
        "Light the furniture with the room's own light: same brightness, colour temperature and soft "
        "shadows as the walls and floor around it. It must not look brighter or cleaner than the room, "
        "like a studio photo pasted in.",
        "Furniture that touches a wall must stay touching it, with a soft shadow where it meets the wall: a "
        "wardrobe against a wall stands flat against it, it never stands out in the room.",
        KEEP_LOOK,
        "Do NOT change the furniture's shape, size, position or viewing angle: keep exactly where each piece "
        "is and how it is turned, as in image 1, even if it is seen from the side. Do not rotate a bed to face "
        "the camera. Do not move, resize, replace or remove any piece.",
        "Do not change the walls, doors, windows, floor, ceiling or camera angle. Do not add anything except "
        "the curtains and bedding described here.",
        CURTAINS,
        *([BED_MADE] if any(b.item.category == "bed" for b in boxes) else []),
        ONCE,
        f"The result must show all {len(boxes)} pieces listed below, each one in the same place as in image 1, "
        "even if it is small or partly hidden. Use the same product, not a similar one.",
        "",
    ]
    for n, b in enumerate(boxes, start=1):
        name = names.get(b.item.product_id, b.item.category)
        where = f", {_where(b.box, size)} of the photo" if size else ""
        turn = f", {facings[n - 1]}" if facings and facings[n - 1] else ""
        ref = (n + 1) if photo_of is None else photo_of[n - 1]
        ref_text = f" Product photo: image {ref}." if ref else " Already drawn from its 3D model in image 1."
        lines.append(f"{n}. {b.item.category}: {name} "
                     f"({b.item.w_cm:.0f} x {b.item.d_cm:.0f} x {b.item.h_cm:.0f} cm{where}{turn}).{ref_text}")
    if missing:
        names_missing = ", ".join(f"{n} ({boxes[n - 1].item.category})" for n in missing if 0 < n <= len(boxes))
        if EXTRA in missing:
            lines += ["", "In the last try you added furniture that is not in the list (for example a second bed). "
                          "Do not add any furniture: only the listed pieces, in their places."]
        if names_missing:
            lines += ["", f"In the last try these pieces were missing or moved: {names_missing}. "
                          "Keep them exactly as they are in image 1."]
    return "\n".join(lines)


# Pieces drawn from their 3D model already show the real product's colours and materials (the model is made
# from the store photo): the image model must keep them, or the photo no longer shows the 3D's furniture.
KEEP_LOOK = ("Each piece in image 1 is the real product the user chose: keep its exact colours, wood tone, "
             "fabric, pattern, handles and shape as they are in image 1, and only make it look photographed "
             "(a brown wooden bed stays brown wood, a grey wardrobe stays grey). Never repaint or restyle a piece.")


# ---------------------------------------------------------------------------
# The 360 view in one image call: every wall's photo in one 2 x 2 grid
# ---------------------------------------------------------------------------
# One call for all walls instead of one per wall: it costs one image (at 2K, so each photo keeps about 1K)
# instead of four, and the image model sees the whole room at once, so the same bed, wardrobe and bedding
# come out the same in every photo. The grid always has 2 x 2 squares (it keeps the photos' own shape);
# squares without a photo stay grey.

GRID_GAP_PX = 24                  # white line between the photos
GRID_TILE_W = 1024                # each photo in the grid, before the image model
GRID_EMPTY = (128, 128, 128)
GRID_PLACES = ("top-left", "top-right", "bottom-left", "bottom-right")


def _grid_box(k: int, tile: tuple[int, int]) -> tuple[int, int, int, int]:
    c, r = k % 2, k // 2
    x, y = c * (tile[0] + GRID_GAP_PX), r * (tile[1] + GRID_GAP_PX)
    return x, y, x + tile[0], y + tile[1]


def grid_tile(first: Image.Image) -> tuple[int, int]:
    """The size of one photo in the grid: GRID_TILE_W wide, the shape of the first photo."""
    return GRID_TILE_W, round(GRID_TILE_W * first.height / first.width)


def make_grid(images: list[Image.Image], tile: tuple[int, int]) -> Image.Image:
    """Up to 4 photos in a 2 x 2 grid (in order: top-left, top-right, bottom-left, bottom-right)."""
    grid = Image.new("RGB", (2 * tile[0] + GRID_GAP_PX, 2 * tile[1] + GRID_GAP_PX), (255, 255, 255))
    for k in range(4):
        x0, y0, x1, y1 = _grid_box(k, tile)
        part = images[k].convert("RGB").resize(tile, Image.Resampling.LANCZOS) if k < len(images) \
            else Image.new("RGB", tile, GRID_EMPTY)
        grid.paste(part, (x0, y0))
    return grid


def grey_share(img: Image.Image) -> float:
    """How much of a photo is the grid's flat empty grey (GRID_EMPTY, give or take 10)."""
    a = np.asarray(img.convert("RGB").resize((128, 96)), dtype=np.int16)
    return float((np.abs(a - np.array(GRID_EMPTY)).max(axis=2) <= 10).mean())


def split_grid(img: Image.Image, n: int, tile: tuple[int, int], sizes: list[tuple[int, int]]) -> list[Image.Image]:
    """The n photos back out of the image model's grid (which may come back at another size), each at its
    own photo's size again."""
    W, H = 2 * tile[0] + GRID_GAP_PX, 2 * tile[1] + GRID_GAP_PX
    sx, sy = img.width / W, img.height / H
    out = []
    for k in range(n):
        x0, y0, x1, y1 = _grid_box(k, tile)
        crop = img.crop((round(x0 * sx), round(y0 * sy), round(x1 * sx), round(y1 * sy)))
        out.append(crop.convert("RGB").resize(sizes[k], Image.Resampling.LANCZOS))
    return out


def grid_prompt(walls: list[Wall], boxes: list[list[ItemBox]], names: dict[str, str], sizes: list[tuple[int, int]],
                facings: list[list[str]], photo_of: list[list[int | None]],
                missing: list[list[int]] | None = None) -> str:
    """Prompt for the grid: image 1 = the grid, then the product photos that were sent (numbered).
    Per photo of the grid: its pieces, as in render_prompt (sizes: each photo's own size, for "left", "centre")."""
    lines = [
        f"Image 1 is a grid of {len(walls)} photos of ONE real room, each taken from inside the room "
        "looking at a different wall, separated by white lines. "
        + ("Grey squares are empty: leave them plain grey. " if len(walls) < 4 else
           "All 4 squares are photos: none of them is empty, never paint a square grey. ") +
        "Furniture was put into the photos (rough renders of the products' 3D models, or pasted product photos). "
        "The other images are product photos, as numbered in the lists below: use them ONLY for colour, fabric "
        "and material, never copy their studio camera angle.",
        "Make every photo in the grid look like a real photograph of this room: fix the lighting, add natural "
        "contact shadows, clean the edges and remove any speckles so each piece sits naturally in the room, lit "
        "by the room's own light (not brighter or cleaner than the room, like a pasted studio photo).",
        "Keep the grid exactly: the same squares, the same white lines, and each photo keeps its own camera angle.",
        "It is the same room in every photo: a piece that shows in several photos must look exactly the same in "
        "each of them (same colour, material and bedding), and the walls, floor and light must match.",
        KEEP_LOOK.replace("image 1", "the grid"),
        "Do NOT change the furniture's shape, size, position or viewing angle: keep exactly where each piece is "
        "and how it is turned, even if it is seen from the side. Do not rotate a bed to face the camera. Do not "
        "move, resize, replace or remove any piece. Furniture that touches a wall stays touching it.",
        "Do not change the walls, doors, windows, floor, ceiling or camera angles. Do not add anything except "
        "the curtains and bedding described here.",
        CURTAINS,
        *([BED_MADE] if any(b.item.category == "bed" for bs in boxes for b in bs) else []),
        ONCE,
    ]
    for k, wall in enumerate(walls):
        lines += ["", f"Photo {k + 1}, {GRID_PLACES[k]} of the grid (looking at the {wall} wall): "
                      + (f"all {len(boxes[k])} pieces below, each in its place:" if boxes[k] else "no furniture.")]
        for n, b in enumerate(boxes[k], start=1):
            name = names.get(b.item.product_id, b.item.category)
            turn = f", {facings[k][n - 1]}" if facings[k][n - 1] else ""
            ref = photo_of[k][n - 1]
            ref_text = f" Product photo: image {ref}." if ref else " Already drawn from its 3D model."
            lines.append(f"{k + 1}.{n} {b.item.category}: {name} ({b.item.w_cm:.0f} x {b.item.d_cm:.0f} x "
                         f"{b.item.h_cm:.0f} cm, {_where(b.box, sizes[k])} of the photo{turn}).{ref_text}")
        gone = (missing or [[]] * len(walls))[k]
        if EXTRA in gone:
            lines.append(f"In the last try photo {k + 1} got furniture that is not in its list (for example a second "
                         "bed): do not add any furniture.")
        moved = ", ".join(f"{k + 1}.{n}" for n in gone if 0 < n <= len(boxes[k]))
        if moved:
            lines.append(f"In the last try these pieces of photo {k + 1} were missing or moved: {moved}. "
                         "Keep them exactly where they are.")
    return "\n".join(lines)


# A piece cut off by the photo's edge (a bed seen from its side, close to the phone) came back as two beds:
# the image model "completed" the cut part as a second piece.
ONCE = ("Each listed piece appears exactly once in its photo. A piece cut off by the edge of a photo stays cut off "
        "at that edge: never draw a second copy of it, whole or in part, anywhere else.")


CHECK_PROMPT = (
    "Image 1 is a guide: a room photo with numbered boxes. Image 2 is a render that should show "
    "furniture inside those boxes. The list says what each box should hold and which way it faces.\n{listing}\n"
    "For each piece answer: present (it is in image 2), in_box (it stands in its box) and turned (it faces "
    "the way the list says; a bed seen from the side must not face the camera).\n"
    "Also list in extra any big furniture in image 2 that stands in no box (for example a second bed, a "
    "wardrobe, sofa, table, desk or chair the list does not have). Curtains, lamps on a table, pictures "
    "and bedding are not extra.\n"
    'Answer only JSON: {{"items": [{{"n": 1, "present": true, "in_box": true, "turned": true}}, ...], '
    '"extra": []}}'
)

# piece number 0 in the check's answer: furniture the image model added that is in no box (a second bed)
EXTRA = 0
EXTRA_WORDS = ("bed", "wardrobe", "closet", "sofa", "couch", "table", "desk", "chair", "dresser", "cabinet",
               "shelf", "shelves", "bench", "armchair")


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
            "num_images": 1, "output_format": "png",
            # the 360 grid (2 x 2 photos) at 2K, so each photo keeps about 1K; one photo at 1K
            "resolution": "2K" if max(pasted.size) > 1600 else "1K"}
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
                        + (f" ({b.facing})" if b.facing else "")
                        for n, b in enumerate(boxes, start=1))
    data = _gemini(CHECK_MODEL, [{"text": CHECK_PROMPT.format(listing=listing)}, _part(guide), _part(render)],
                   api_key, want_image=False)
    text = "".join(p.get("text", "") for c in data.get("candidates", [])
                   for p in c.get("content", {}).get("parts", []))
    return parse_check(text, len(boxes))


def parse_check(text: str, n_items: int) -> tuple[bool, list[int]]:
    """Read the checker's JSON. Anything unreadable counts as a failed check.
    Furniture the image model added (extra) comes back as piece EXTRA (0), first in the list."""
    try:
        start, end = text.index("{"), text.rindex("}") + 1
        answer = json.loads(text[start:end])
        found = {int(i["n"]): bool(i.get("present")) and bool(i.get("in_box")) and bool(i.get("turned", True))
                 for i in answer.get("items", [])}
        # only real furniture counts (the checker sometimes lists curtains or a lamp anyway)
        extra = any(word in str(e).lower() for e in answer.get("extra") or [] for word in EXTRA_WORDS)
    except (ValueError, KeyError, TypeError, AttributeError):
        return False, list(range(1, n_items + 1))
    missing = ([EXTRA] if extra else []) + [n for n in range(1, n_items + 1) if not found.get(n, False)]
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


def model_file(product_id: str) -> Path | None:
    """The same .glb the 3D tab shows (GET /products/{id}/model): the TRELLIS model, or else the free box
    at the catalog size with the product photo on its front, made now if missing. Both are turned and
    placed exactly like the solver says, so the render and the 3D match. None only if no box can be made."""
    from ml.vision import product_to_3d as p3d          # here, not at the top: keeps the two modules apart

    if p3d.model_kind(product_id) is not None:
        return p3d.MODELS_DIR / f"{product_id}.glb"
    row = p3d.load_catalog().get(product_id)
    if row is None:
        return None
    try:
        path, _ = p3d.model_for(row, use_trellis=False)     # the free box, never TRELLIS
        return path
    except Exception:                                     # no product photo to put on it: paste instead
        return None


# ---------------------------------------------------------------------------
# Wall photos as textures for the walk-around 3D (Screen 6)
# ---------------------------------------------------------------------------

TEXTURE_PX_PER_CM = 3.0     # 3 px per cm: a 4 m wall becomes a 1200 px wide picture
TEXTURE_MAX_PX = 2048


def wall_texture(photo: Image.Image, corners: list[tuple[float, float]], wall: Wall, room: RoomInfo) -> Image.Image:
    """The photographed wall, straightened: the part of the photo inside its 4 corners (top-left,
    top-right, bottom-right, bottom-left), stretched to a flat rectangle the wall's real shape
    (wall length x room height). Laid on the wall in the 3D, the room looks like the user's own."""
    length, height = room.wall_length(wall), room.height_cm
    k = min(TEXTURE_PX_PER_CM, TEXTURE_MAX_PX / max(length, height))
    w, h = max(1, round(length * k)), max(1, round(height * k))
    rect = np.array([(0, 0), (w, 0), (w, h), (0, h)], float)
    H = _homography(rect, np.array(corners, float))       # texture pixel -> photo pixel
    H = H / H[2, 2]
    coeffs = (H[0, 0], H[0, 1], H[0, 2], H[1, 0], H[1, 1], H[1, 2], H[2, 0], H[2, 1])
    return photo.convert("RGB").transform((w, h), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)


def composite_render(photo: Image.Image, boxes: list[ItemBox], room: RoomInfo | None = None,
                     wall: Wall | None = None, corners: list[tuple[float, float]] | None = None,
                     openings=()) -> Image.Image:
    """Put every product into the photo in its right place, before the image model.

    With room and wall: soft floor shadows first, then products that have a real 3D model are
    drawn from the camera's angle (backend/tools/render3d.py). Products without one, or when no
    room is given, are pasted from their front photo (or a labelled block if there is no photo).
    corners: the wall's 4 corners in the photo, so the 3D models use the real camera.
    openings: the room's doors and windows (kept for callers; curtains are now the image model's job, CURTAINS).
    """
    out = photo.convert("RGB")
    three_d: list[ItemBox] = []
    if room is not None and wall is not None:
        from backend.tools import render3d

        cam = camera(wall, room, out.size, corners)
        on_floor = [b.item for b in boxes if b.base_cm == 0]     # a lamp on a nightstand casts no floor shadow
        out = render3d.floor_shadows(out, on_floor, cam)
        out = render3d.wall_shadows(out, on_floor, cam, room, wall)
        three_d = [b for b in boxes if model_file(b.item.product_id)]
    out = out.convert("RGBA")

    for n, b in enumerate(boxes, start=1):
        if b in three_d:
            continue
        x1, y1, x2, y2 = b.box
        bw, bh = x2 - x1, y2 - y1
        src = front_image(b.item.product_id)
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

    if three_d:
        meshes = [render3d.match_colours(render3d.place(b.item, model_file(b.item.product_id), b.base_cm),
                                         front_image(b.item.product_id), photo) for b in three_d]
        out = Image.alpha_composite(out, render3d.rasterize(meshes, cam, out.size))
    return out.convert("RGB")
