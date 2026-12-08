"""
product_to_3d.py

Owner: Person 2 (Vision)
Purpose: Product photos -> background removal -> TRELLIS.2 -> GLB scaled to catalog W x D x H -> CLIP quality score.
"""

import base64
import csv
import io
import os
import re
import shutil
import sys
from pathlib import Path

import httpx
import numpy as np
import trimesh
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
CATALOG_DIR = REPO_ROOT / "data" / "catalog"
MODELS_DIR = CATALOG_DIR / "models"      # .glb files go here
# Models already paid for, kept in git so every machine and the deploy start with them (never paid twice).
# Copied into MODELS_DIR when a product has no file there yet. Add new ones with: python ml\vision\product_to_3d.py --save-seed
SEED_DIR = CATALOG_DIR / "models_seed"

TRELLIS_URL = "https://fal.run/fal-ai/trellis-2"
MAX_STRETCH = 0.20     # more than 20% difference between axes = the 3D shape is off
NO_TRELLIS = {"rug"}   # flat pieces: TRELLIS cannot make them, the box with the photo on top is better


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def no_spend() -> bool:
    """Free test mode (GHURFA_NO_SPEND=1): nothing that costs money runs. Everything no_trellis() does,
    and no image model either: the render is the 3D models drawn into the photo."""
    return _flag("GHURFA_NO_SPEND")


def no_trellis() -> bool:
    """Cheap test mode (GHURFA_NO_TRELLIS=1, or GHURFA_NO_SPEND=1): no new TRELLIS model (about $0.25 per
    product); pieces without one stay free boxes, and the design uses products that already have a real
    3D model where the catalog has one of that kind. The realistic render (fal) still runs."""
    return no_spend() or _flag("GHURFA_NO_TRELLIS")


def trellis_limit() -> int:
    """How many products may get a real model in all (each costs about $0.25, once). GHURFA_TRELLIS_LIMIT."""
    return int(os.environ.get("GHURFA_TRELLIS_LIMIT", "100"))


def ready_only() -> bool:
    """Only products that already have a 3D model may be picked (when one fits): in the test modes, and
    for good once the TRELLIS limit is reached (no more new models can be made)."""
    return no_trellis() or trellis_used() >= trellis_limit()


def modelled_ids() -> set[str]:
    """Products that already have a real TRELLIS model (here or saved in SEED_DIR): free to show."""
    out = set()
    for folder in (MODELS_DIR, SEED_DIR):
        if folder.exists():
            out |= {g.stem for g in folder.glob("*.glb")
                    if not g.stem.endswith(("_raw", "_trial")) and not g.with_suffix(".box").exists()}
    return out


def seed(pid: str) -> None:
    """Copies this product's saved model (and its .box marker) from SEED_DIR if MODELS_DIR has none."""
    src = SEED_DIR / f"{pid}.glb"
    if not src.exists() or (MODELS_DIR / f"{pid}.glb").exists():
        return
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, MODELS_DIR / f"{pid}.glb")
    if (SEED_DIR / f"{pid}.box").exists():
        shutil.copyfile(SEED_DIR / f"{pid}.box", MODELS_DIR / f"{pid}.box")


def seed_all() -> int:
    """Copies every saved model that MODELS_DIR does not have yet. Returns how many were copied."""
    before = len(list(MODELS_DIR.glob("*.glb"))) if MODELS_DIR.exists() else 0
    for src in SEED_DIR.glob("*.glb") if SEED_DIR.exists() else []:
        seed(src.stem)
    return len(list(MODELS_DIR.glob("*.glb"))) - before if MODELS_DIR.exists() else 0


def save_seed() -> int:
    """Copies every finished model (and marker) from MODELS_DIR into SEED_DIR, to commit them. Skips _raw files."""
    SEED_DIR.mkdir(parents=True, exist_ok=True)
    n = 0
    for glb in MODELS_DIR.glob("*.glb"):
        if glb.stem.endswith(("_raw", "_trial")):
            continue
        shutil.copyfile(glb, SEED_DIR / glb.name)
        if glb.with_suffix(".box").exists():
            shutil.copyfile(glb.with_suffix(".box"), SEED_DIR / glb.with_suffix(".box").name)
        n += 1
    return n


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

    # this makes every material non-metal: TRELLIS often marks furniture as metal (metallicFactor 1),
    # and three.js draws metal with no reflection map almost black, so the real colours would not show
    for geom in scene.geometry.values():
        material = getattr(geom.visual, "material", None)
        if isinstance(material, trimesh.visual.material.PBRMaterial):
            material.metallicFactor = 0.0
            material.metallicRoughnessTexture = None

    # this moves it so it is centred and its bottom is on the floor (y = 0)
    (x0, y0, z0), (x1, _, z1) = scene.bounds
    scene.apply_translation([-(x0 + x1) / 2, -y0, -(z0 + z1) / 2])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    scene.export(out_path)

    # this measures how unevenly we had to stretch it
    return round(max(sx, sy, sz) / min(sx, sy, sz) - 1, 3)

# --- Part 4: fallback, a box at the real size with the product photo on the front ---

# A box with no photo (the store refused it) gets a plain colour per kind, like the 3D tab's boxes
PLAIN_COLOURS = {"bed": (184, 146, 110), "wardrobe": (230, 222, 204), "nightstand": (140, 107, 78),
                 "rug": (146, 160, 112), "lighting": (70, 58, 50), "decor": (160, 176, 128),
                 "sofa": (150, 130, 110), "table": (140, 107, 78), "desk_chair": (120, 100, 85)}


def fallback_box(image_path: Path | None, out_path: Path, w_cm: float, d_cm: float, h_cm: float,
                 colour: tuple[int, int, int] = (180, 170, 155), photo_on_top: bool = False) -> Path:
    """A simple stand-in: right size, photo on the front, the photo's average colour on the other sides.
    image_path None: no photo could be had, so the whole box is `colour`. Size and place stay exact.
    photo_on_top: the photo on the top too (rugs: the side you see, their pattern instead of one flat colour)."""
    w, d, h = w_cm / 100, d_cm / 100, h_cm / 100            # metres

    #this builds one texture: the product photo on the left, a strip of its average colour on the right
    photo = Image.open(image_path).convert("RGB") if image_path else Image.new("RGB", (512, 512), colour)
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
        if i == 0 or (i == 4 and photo_on_top):
            uv += [(0, 0), (photo_u, 0), (photo_u, 1), (0, 1)]
        else:
            uv += [(strip_u, 0.5)] * 4

    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    # this sets a plain, non-metal material: without metallicFactor=0 glTF counts it as metal (1.0),
    # and three.js draws metal without a reflection map as almost black
    material = trimesh.visual.material.PBRMaterial(baseColorTexture=texture, baseColorFactor=[255, 255, 255, 255],
                                                   metallicFactor=0.0, roughnessFactor=0.9)
    mesh.visual = trimesh.visual.TextureVisuals(uv=uv, material=material)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(out_path)
    return out_path


# --- Part 5: Gemini picks the best photos (free tier): one for TRELLIS, one for the box ---

GEMINI_MODEL = os.environ.get("GHURFA_PICK_MODEL", "gemini-3.1-flash-lite")   # fast, free tier; picking a photo is an easy task
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
PICK_PROMPT = (
    "These are {n} photos of the same furniture product, numbered 1 to {n} in order. Pick two of them:\n"
    "A) the best input for turning one photo into a 3D model: the whole product, all doors and drawers "
    "closed, seen from a three-quarter angle (front and one side visible), plain white background.\n"
    "B) the best straight front view: the whole product seen from directly in front, doors and drawers closed.\n"
    "Answer only the two numbers as A,B, for example 3,2"
)


def candidate_photos(pid: str) -> list[Path]:
    """All photos we have of a product: p_2008.jpg, p_2008_b.jpg, _c, _d."""
    folder = CATALOG_DIR / "images"
    return [p for p in [folder / f"{pid}.jpg"] + [folder / f"{pid}_{c}.jpg" for c in "bcd"] if p.exists()]


def ask_gemini(photos: list[Path]) -> tuple[int, int] | None:
    """(index for 3D, index for the box), 0-based. None if Gemini could not answer."""
    key = os.environ.get("GEMINI_API_KEY")
    if len(photos) < 2:
        return 0, 0                      # only one photo: nothing to choose
    if not key:
        return None
    parts = [{"text": PICK_PROMPT.format(n=len(photos))}]
    for p in photos:
        img = Image.open(p).convert("RGB")
        img.thumbnail((512, 512))                       # small is enough to judge, and cheaper
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}})
    try:
        r = httpx.post(GEMINI_URL, json={"contents": [{"parts": parts}]},
                       headers={"x-goog-api-key": key}, timeout=180)
        r.raise_for_status()
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
        a, b = (int(n) for n in re.findall(r"\d+", text)[:2])
        if 1 <= a <= len(photos) and 1 <= b <= len(photos):
            return a - 1, b - 1
        raise ValueError(f"numbers out of range: {text!r}")
    except Exception as exc:
        print(f"Gemini could not pick ({exc}), using the main photo")
        return None


def chosen_photos(pid: str) -> dict[str, Path] | None:
    """{"3d": photo for TRELLIS, "box": photo for the box}. Saved in 3d_inputs.csv: we ask Gemini
    once per product, and you can fix any choice by hand in that file."""
    choices_file = CATALOG_DIR / "3d_inputs.csv"
    folder = CATALOG_DIR / "images"
    if choices_file.exists():
        with open(choices_file, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row["product_id"] == pid:
                    return {"3d": folder / row["image_3d"], "box": folder / row["image_box"]}

    photos = candidate_photos(pid)
    if not photos:
        return None
    picked = ask_gemini(photos)
    if picked is None:                   # not saved, so we ask again next time
        return {"3d": photos[0], "box": photos[0]}
    i3d, ibox = picked

    # this saves the choice so we never ask again for this product
    new_file = not choices_file.exists()
    with open(choices_file, "a", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(["product_id", "image_3d", "image_box"])
        writer.writerow([pid, photos[i3d].name, photos[ibox].name])
    return {"3d": photos[i3d], "box": photos[ibox]}


def as_data_uri(path: Path) -> str:
    """A local photo as a data URI, so TRELLIS can read it without a public link."""
    img = Image.open(path).convert("RGB")
    img.thumbnail((1024, 1024))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


# --- Part 6: one function that always gives a 3D file for a product ---

# Stores refuse downloads that do not look like a browser: the server has no product photos of its own
# (data/catalog/images is not in git), so it downloads them like one.
BROWSER_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                 "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
                   "Accept": "image/avif,image/webp,image/png,image/jpeg,*/*;q=0.8"}


def product_photo(row: dict) -> Path:
    """The product's main photo on disk; downloaded from the store if we don't have it yet.
    Raises if the store sends no image (blocked, moved), so nothing broken is saved."""
    local = CATALOG_DIR / "images" / row["image_file"]
    if not local.exists():
        r = httpx.get(row["image_url"], timeout=60, headers=BROWSER_HEADERS, follow_redirects=True)
        r.raise_for_status()
        Image.open(io.BytesIO(r.content)).verify()        # a real picture, not an error page
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(r.content)
    return local


def make_trellis(row: dict) -> bool:
    """Try a real 3D model with TRELLIS.2 (about $0.25). True if <pid>.glb is now a real model.

    The new model is written next to the old file first, so a failed try never breaks a box we already have.
    """
    pid = row["product_id"]
    w, d, h = float(row["width_cm"]), float(row["depth_cm"]), float(row["height_cm"])
    final, trial = MODELS_DIR / f"{pid}.glb", MODELS_DIR / f"{pid}_trial.glb"
    try:
        photos = chosen_photos(pid)              # best photos, picked by Gemini (or by you)
        raw_path = MODELS_DIR / f"{pid}_raw.glb"
        if raw_path.exists():                   # TRELLIS was already paid for this product: reuse its answer
            raw = raw_path
        else:
            try:
                raw = generate_glb(as_data_uri(photos["3d"]) if photos else row["image_url"], raw_path)
            except httpx.HTTPStatusError:       # fal refused the local photo: use the store's link
                raw = generate_glb(row["image_url"], raw_path)
        stretch = scale_to_catalog(raw, trial, w, d, h)
        if stretch > MAX_STRETCH:
            print(f"{pid}: stretch {stretch:.0%}, keeping the box")
            return False
        trial.replace(final)
        (MODELS_DIR / f"{pid}.box").unlink(missing_ok=True)
        return True
    except Exception as exc:                  # no key, no credit, fal down, bad image...
        print(f"{pid}: TRELLIS failed ({exc}), keeping the box")
        return False
    finally:
        trial.unlink(missing_ok=True)


def make_box(row: dict, trellis_tried: bool = False) -> Path:
    """The free stand-in box, from the straight front photo. The .box marker says "this is only a box";
    it says "tried" when TRELLIS already failed for this product, so we never pay for it again."""
    pid = row["product_id"]
    w, d, h = float(row["width_cm"]), float(row["depth_cm"]), float(row["height_cm"])
    final = MODELS_DIR / f"{pid}.glb"
    photos = chosen_photos(pid)
    try:
        photo = photos["box"] if photos else product_photo(row)
    except Exception:                       # the store refused the photo: a plain box, same size and place
        photo = None
    flat = row.get("category") in NO_TRELLIS
    fallback_box(photo, final, w, d, h, PLAIN_COLOURS.get(row.get("category", ""), (180, 170, 155)), photo_on_top=flat)
    # "top": a flat piece's box with its photo on top (older rug boxes without it are made again, see model_for)
    (MODELS_DIR / f"{pid}.box").write_text("tried" if trellis_tried else ("top" if flat else ""))
    return final


def model_kind(pid: str) -> str | None:
    """"trellis", "box", or None if there is no 3D file yet."""
    seed(pid)
    if not (MODELS_DIR / f"{pid}.glb").exists():
        return None
    return "box" if (MODELS_DIR / f"{pid}.box").exists() else "trellis"


def trellis_used() -> int:
    """How many products TRELLIS was already paid for: real models, plus tries that failed."""
    seed_all()
    if not MODELS_DIR.exists():
        return 0
    used = 0
    for glb in MODELS_DIR.glob("*.glb"):
        marker = glb.with_suffix(".box")
        if not marker.exists() or marker.read_text() == "tried":
            used += 1
    return used


def worth_trying_trellis(pid: str) -> bool:
    """True if a real model could still be made: no file yet, or a box for which TRELLIS was never tried."""
    if no_trellis():
        return False
    row = load_catalog().get(pid)
    if row is not None and row.get("category") in NO_TRELLIS:
        return False
    marker = MODELS_DIR / f"{pid}.box"
    return model_kind(pid) is None or (marker.exists() and marker.read_text() != "tried")


def model_for(row: dict, use_trellis: bool = True) -> tuple[Path, str]:
    """3D file for one catalog row -> (path, kind). kind is "trellis" (real 3D model) or "box" (stand-in).

    1. Already made before -> reuse it, free. (Delete the .glb to make it again.)
    2. Else TRELLIS.2 (about $0.25) -> scale to the catalog size.
    3. TRELLIS failed, or the shape came out wrong (stretch > 15%) -> fallback box.
    """
    pid = row["product_id"]
    final = MODELS_DIR / f"{pid}.glb"

    # 1. this reuses a model made before, so we never pay twice for the same product
    kind = model_kind(pid)
    if kind == "box" and row.get("category") in NO_TRELLIS and (MODELS_DIR / f"{pid}.box").read_text() != "top":
        return make_box(row), "box"           # an older rug box (one flat colour on top): made again, free
    if kind:
        return final, kind

    # 2. this asks TRELLIS for a real model (never for flat pieces like rugs, never in test mode)
    use_trellis = use_trellis and row.get("category") not in NO_TRELLIS and not no_trellis()
    if use_trellis and make_trellis(row):
        return final, "trellis"

    # 3. this makes the fallback box
    return make_box(row, trellis_tried=use_trellis), "box"


def upgrade_to_trellis(row: dict) -> str:
    """Turn a box (or nothing) into a real model if we never tried before. Returns the kind afterwards."""
    pid = row["product_id"]
    if worth_trying_trellis(pid) and not make_trellis(row):
        make_box(row, trellis_tried=True)
    return model_kind(pid) or "box"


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
    # keep the models you made (to commit them): python ml\vision\product_to_3d.py --save-seed
    if sys.argv[1:] == ["--save-seed"]:
        print(f"saved {save_seed()} models to {SEED_DIR}")
        sys.exit(0)
    catalog = load_catalog()
    pid = sys.argv[1]
    path, kind = model_for(catalog[pid], use_trellis="--box" not in sys.argv)
    size = trimesh.load(path, force="scene").extents * 100
    print(f"{pid}: {kind}, {size[0]:.0f} x {size[2]:.0f} x {size[1]:.0f} cm (W x D x H) -> {path.name}")
