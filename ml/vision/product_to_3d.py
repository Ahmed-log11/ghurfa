"""
product_to_3d.py

Owner: Person 2 (Vision)
Purpose: Product photos -> background removal -> TRELLIS.2 -> GLB scaled to catalog W x D x H -> CLIP quality score.
"""

import os
import sys
from pathlib import Path

import httpx
import numpy as np
import trimesh
from PIL import Image
import csv

REPO_ROOT = Path(__file__).resolve().parents[2]
CATALOG_DIR = REPO_ROOT / "data" / "catalog"
MODELS_DIR = CATALOG_DIR / "models"      # .glb files go here

TRELLIS_URL = "https://fal.run/fal-ai/trellis-2"
MAX_STRETCH = 0.15     # more than 15% difference between axes = the 3D shape is off


# --- Part 2: photo -> 3D model with TRELLIS.2 on fal.ai ---

def generate_glb(image_url: str, out_path: Path, resolution: int = 512) -> Path:
    """Send one product photo to TRELLIS.2 and save the 3D model it returns."""
    key = os.environ.get("FAL_KEY")
    if not key:
        raise RuntimeError("Set FAL_KEY first:  $env:FAL_KEY=\"...\"")

    # this sends the request and waits for the 3D model (about 30-60 seconds)
    body = {
        "image_url": image_url,
        "resolution": resolution,
        "decimation_target": 50000,   # fewer triangles: small file that loads fast in the browser
        "texture_size": 1024,
    }
    r = httpx.post(TRELLIS_URL, json=body, headers={"Authorization": f"Key {key}"}, timeout=300)
    r.raise_for_status()
    glb_url = r.json()["model_glb"]["url"]

    # this downloads the .glb file and saves it
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(httpx.get(glb_url, timeout=120).content)
    return out_path


# --- Part 3: resize the model to the real catalog size ---

def scale_to_catalog(raw_path: Path, out_path: Path, w_cm: float, d_cm: float, h_cm: float) -> float:
    """Resize the model to the catalog size (glTF uses metres, y is up) and stand it on the floor.

    Returns the stretch: 0 = resized the same in every direction (the shape was right).
    """
    scene = trimesh.load(raw_path, force="scene")
    ex, ey, ez = scene.extents                       # model size now: x = width, y = height, z = depth

    # this stretches each axis to the real size in metres
    sx, sy, sz = w_cm / 100 / ex, h_cm / 100 / ey, d_cm / 100 / ez
    scene.apply_transform(np.diag([sx, sy, sz, 1.0]))

    # this moves it so it is centred and its bottom is on the floor (y = 0)
    (x0, y0, z0), (x1, _, z1) = scene.bounds
    scene.apply_translation([-(x0 + x1) / 2, -y0, -(z0 + z1) / 2])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    scene.export(out_path)

    # this measures how unevenly we had to stretch it
    return round(max(sx, sy, sz) / min(sx, sy, sz) - 1, 3)

# --- Part 4: fallback, a box at the real size with the product photo on the front ---

def fallback_box(image_path: Path, out_path: Path, w_cm: float, d_cm: float, h_cm: float) -> Path:
    """A simple stand-in: right size, photo on the front, the photo's average colour on the other sides."""
    w, d, h = w_cm / 100, d_cm / 100, h_cm / 100            # metres

    #this builds one texture: the product photo on the left, a strip of its average colour on the right
    photo = Image.open(image_path).convert("RGB")
    # this crops away the white background around the product, so the product fills the front
    not_white = Image.eval(photo.convert("L"), lambda v: 255 if v < 235 else 0)
    box = not_white.getbbox()
    if box:
        photo = photo.crop(box)
    # this paints any white left in the corners with the product's average colour
    avg_bg = Image.new("RGB", photo.size, tuple(int(c) for c in np.asarray(photo).reshape(-1, 3).mean(axis=0)))
    product_mask = Image.eval(photo.convert("L"), lambda v: 255 if v < 235 else 0)
    photo = Image.composite(photo, avg_bg, product_mask)
    photo = photo.resize((512, 512))
    avg = tuple(int(c) for c in np.asarray(photo).reshape(-1, 3).mean(axis=0))
    texture = Image.new("RGB", (576, 512), avg)
    texture.paste(photo, (0, 0))
    photo_u, strip_u = 512 / 576, (512 + 32) / 576           # where the photo ends, middle of the strip

    # this builds the 6 sides; each side has its own 4 corners so it can have its own texture part
    x, z = w / 2, d / 2
    sides = [
        [(-x, 0, z), (x, 0, z), (x, h, z), (-x, h, z)],        # front (+z): the photo
        [(x, 0, -z), (-x, 0, -z), (-x, h, -z), (x, h, -z)],    # back
        [(x, 0, z), (x, 0, -z), (x, h, -z), (x, h, z)],        # right
        [(-x, 0, -z), (-x, 0, z), (-x, h, z), (-x, h, -z)],    # left
        [(-x, h, z), (x, h, z), (x, h, -z), (-x, h, -z)],      # top
        [(-x, 0, -z), (x, 0, -z), (x, 0, z), (-x, 0, z)],      # bottom
    ]
    vertices, faces, uv = [], [], []
    for i, corners in enumerate(sides):
        start = len(vertices)
        vertices += corners
        faces += [[start, start + 1, start + 2], [start, start + 2, start + 3]]
        if i == 0:
            uv += [(0, 0), (photo_u, 0), (photo_u, 1), (0, 1)]
        else:
            uv += [(strip_u, 0.5)] * 4

    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    mesh.visual = trimesh.visual.TextureVisuals(uv=uv, image=texture)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(out_path)
    return out_path

# --- Part 5: one function that always gives a 3D file for a product ---

def product_photo(row: dict) -> Path:
    """The product's main photo on disk; downloaded from the store if we don't have it yet."""
    local = CATALOG_DIR / "images" / row["image_file"]
    if not local.exists():
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(httpx.get(row["image_url"], timeout=60).content)
    return local


def model_for(row: dict, use_trellis: bool = True) -> tuple[Path, str]:
    """3D file for one catalog row -> (path, kind). kind is "trellis" (real 3D model) or "box" (stand-in).

    1. Already made before -> reuse it, free. (Delete the .glb to make it again.)
    2. Else TRELLIS.2 (about $0.25) -> scale to the catalog size.
    3. TRELLIS failed, or the shape came out wrong (stretch > 15%) -> fallback box.
    """
    pid = row["product_id"]
    w, d, h = float(row["width_cm"]), float(row["depth_cm"]), float(row["height_cm"])
    final = MODELS_DIR / f"{pid}.glb"
    box_marker = MODELS_DIR / f"{pid}.box"        # empty file: "this .glb is only a box"

    # 1. this reuses a model made before, so we never pay twice for the same product
    if final.exists():
        return final, "box" if box_marker.exists() else "trellis"

    # 2. this asks TRELLIS for a real model
    if use_trellis:
        try:
            raw = generate_glb(row["image_url"], MODELS_DIR / f"{pid}_raw.glb")
            stretch = scale_to_catalog(raw, final, w, d, h)
            if stretch <= MAX_STRETCH:
                box_marker.unlink(missing_ok=True)
                return final, "trellis"
            print(f"{pid}: stretch {stretch:.0%}, using a box instead")
        except Exception as exc:              # no key, no credit, fal down, bad image...
            print(f"{pid}: TRELLIS failed ({exc}), using a box instead")

    # 3. this makes the fallback box
    fallback_box(product_photo(row), final, w, d, h)
    box_marker.touch()
    return final, "box"


def load_catalog() -> dict[str, dict]:
    """product_id -> catalog row, from every product CSV in data/catalog (products.csv, mock, ...)."""
    rows = {}
    for path in CATALOG_DIR.glob("*.csv"):
        with open(path, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row.get("product_id") and row.get("width_cm"):
                    rows[row["product_id"]] = row
    return rows


if __name__ == "__main__":
    # one product:      python ml\vision\product_to_3d.py p_2006
    # box only (free):  python ml\vision\product_to_3d.py p_2008 --box
    catalog = load_catalog()
    pid = sys.argv[1]
    path, kind = model_for(catalog[pid], use_trellis="--box" not in sys.argv)
    size = trimesh.load(path, force="scene").extents * 100
    print(f"{pid}: {kind}, {size[0]:.0f} x {size[2]:.0f} x {size[1]:.0f} cm (W x D x H) -> {path.name}")