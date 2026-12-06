"""
try_render.py

Owner: Person 2 (Vision)
Purpose: Try the render on one real room photo with real catalog products, and save every step.

    python ml\\vision\\try_render.py <room photo> <room width cm> <room length cm> [--height 300]
                                     [--bed p_2006] [--stand p_2008] [--pick | --corners x,y x,y x,y x,y]

The photo must face the room's back wall (we call it north). A bed goes against that wall, with a
nightstand on each side.
--pick     opens the photo: click the back wall's 4 corners (top-left, top-right, bottom-right,
           bottom-left), like the user will on screen 2. The script prints them so you can reuse
           them with --corners next time.
--corners  the same 4 corners typed in. Without --pick or --corners the camera is guessed.

Output in data/renders/try/: 1_guide.png (where each product should go, with the wall outline the
camera sees), 2_pasted.png (3D models drawn in, or product photos where there is no 3D model yet),
3_final.png (after the image model; needs FAL_KEY). Costs about $0.04 with FAL_KEY set; free without it.
"""

import argparse
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # so "backend" can be imported

from backend.schemas.room import Item, RoomInfo                 # noqa: E402
from backend.tools import render as rt                          # noqa: E402
from ml.vision.product_to_3d import load_catalog               # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "data" / "renders" / "try"
CORNER_NAMES = ["top-left", "top-right", "bottom-right", "bottom-left"]


def item(row: dict, x: float, y: float) -> Item:
    """A catalog row placed at (x, y), facing into the room."""
    return Item(product_id=row["product_id"], category=row["category"], x_cm=x, y_cm=y, rotation_deg=0,
                w_cm=float(row["width_cm"]), d_cm=float(row["depth_cm"]), h_cm=float(row["height_cm"]),
                price_sar=float(row["price_sar"]), reason="try_render")


def pick_corners(photo: Image.Image) -> list[tuple[float, float]]:
    """Opens the photo; you click the 4 wall corners in order. Same as the user's taps on screen 2."""
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(10, 8))
    ax.imshow(photo)
    ax.set_title("Click the back wall corners: " + ", ".join(CORNER_NAMES))
    pts = plt.ginput(4, timeout=0)
    plt.close(fig)
    if len(pts) != 4:
        sys.exit("need 4 clicks")
    return [(round(x), round(y)) for x, y in pts]


def outline(img: Image.Image, cam: rt.Camera, room: RoomInfo) -> Image.Image:
    """The back wall's edges as this camera sees them, in yellow: they should sit on the real edges."""
    W, H = room.width_cm, room.height_cm
    u, v, _ = cam.project(np.array([(0, 0, H), (W, 0, H), (W, 0, 0), (0, 0, 0)], float))
    out = img.copy()
    pts = list(zip(u.tolist(), v.tolist()))
    ImageDraw.Draw(out).line(pts + pts[:1], fill="#EF9F27", width=3)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("photo", type=Path)
    ap.add_argument("width", type=float)
    ap.add_argument("length", type=float)
    ap.add_argument("--height", type=float, default=300)
    ap.add_argument("--bed", default="p_2006")
    ap.add_argument("--stand", default="p_2008")
    ap.add_argument("--pick", action="store_true")
    ap.add_argument("--corners", nargs=4, metavar="X,Y")
    args = ap.parse_args()

    catalog = load_catalog()
    bed, stand = catalog[args.bed], catalog[args.stand]
    photo = Image.open(args.photo).convert("RGB")

    # this gets the wall corners: clicked, typed in, or none (guessed camera)
    corners = None
    if args.pick:
        corners = pick_corners(photo)
        print("corners:", " ".join(f"{x},{y}" for x, y in corners))
    elif args.corners:
        corners = [tuple(float(n) for n in c.split(",")) for c in args.corners]

    # this places the bed against the back wall, in the middle, with a nightstand on each side
    room = RoomInfo(type="bedroom", width_cm=args.width, length_cm=args.length,
                    height_cm=args.height, qibla_deg=0)
    bw, bd = float(bed["width_cm"]), float(bed["depth_cm"])
    sw, sd = float(stand["width_cm"]), float(stand["depth_cm"])
    gap = bw / 2 + sw / 2 + 5
    W = args.width
    items = [item(bed, W / 2, bd / 2 + 2), item(stand, W / 2 - gap, sd / 2 + 2), item(stand, W / 2 + gap, sd / 2 + 2)]

    cam = rt.camera("north", room, photo.size, corners)
    if corners:
        found = rt.camera_from_corners(corners, "north", room, photo.size) is not None
        print("camera from your corners" if found else "corners did not make sense: camera guessed")
    else:
        print("no corners: camera guessed")
    boxes = rt.project_items(room, items, "north", photo.size, corners)
    print(f"{len(boxes)} of {len(items)} products are visible in the photo")
    OUT.mkdir(parents=True, exist_ok=True)

    # this saves each step so you can see where it goes right or wrong
    outline(rt.guide_image(photo, boxes), cam, room).save(OUT / "1_guide.png")
    pasted = rt.composite_render(photo, boxes, room, "north", corners)
    pasted.save(OUT / "2_pasted.png")
    print("saved 1_guide.png and 2_pasted.png in", OUT)

    key = os.environ.get("FAL_KEY")
    if not key:
        print("no FAL_KEY: stopping before the image model")
        return
    names = {pid: row["name"] for pid, row in catalog.items()}
    prompt = rt.render_prompt(boxes, names)
    refs = [rt.product_image(b.item.product_id) for b in boxes]
    final = rt.fal_render(pasted, refs, prompt, key)
    final.save(OUT / "3_final.png")
    print("saved 3_final.png")


if __name__ == "__main__":
    main()
