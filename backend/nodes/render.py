"""
render.py

Owner: Person 2 (Vision)
Purpose: Render node: generates the render, checks it matches the layout, retries up to 3 times.
Reads (Room state): photos, items
Writes (Room state): renders

Flow: pick the photo that shows the most placed items -> project the layout into it
(backend/tools/render.py) -> paste the real product photos into their boxes -> the image
model (fal.ai) makes it photoreal without changing the products -> check against the guide
(Gemini) -> one retry, told which pieces were missing. Without FAL_KEY, or if the API fails, the pasted image is
the render (always in the right place, verified=False).

Keys (environment): FAL_KEY for the image model, GEMINI_API_KEY for the check (free tier).
With FAL_KEY but no GEMINI_API_KEY there is no check: one try, verified=False.

Files: renders are saved under $GHURFA_RENDERS_DIR (default: $GHURFA_UPLOADS_DIR/_renders, else
data/renders), served as
/renders/<room_id>/<render_id>.png.
"""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from PIL import Image

from backend.graph.events import step
from backend.graph.state import GraphState, node_update
from backend.nodes.room_scout import fit, photo_path
from backend.schemas.room import Photo, Render, Room
from backend.tools import render as rt

NODE = "render"
LABEL = "Render"
MAX_RETRIES = 2        # two tries: the second is told what the first one missed (each try costs one image call)
SMALL_BOX = 0.004      # a piece covering less than 0.4% of the photo (a small lamp, a vase) does not fail the check

REPO_ROOT = Path(__file__).resolve().parents[2]

# (pasted image, guide, product photos, prompt) -> photoreal image
Renderer = Callable[[Image.Image, Image.Image, list, str], Image.Image]
# (guide, render, boxes) -> (passed, missing box numbers)
Checker = Callable[[Image.Image, Image.Image, list], tuple[bool, list[int]]]


def renders_dir() -> Path:
    """$GHURFA_RENDERS_DIR; else next to the photos (on the deploy's volume with them, so a redeploy keeps
    the renders: docs/DEPLOY.md mounts the volume at $GHURFA_UPLOADS_DIR); else data/renders."""
    if os.environ.get("GHURFA_RENDERS_DIR"):
        return Path(os.environ["GHURFA_RENDERS_DIR"])
    if os.environ.get("GHURFA_UPLOADS_DIR"):
        return Path(os.environ["GHURFA_UPLOADS_DIR"]) / "_renders"
    return REPO_ROOT / "data" / "renders"


def default_models() -> tuple[Renderer | None, Checker | None]:
    """fal.ai renderer if FAL_KEY is set, Gemini checker if GEMINI_API_KEY is set.
    Test mode (GHURFA_NO_SPEND=1): neither, so the render is the 3D models drawn into the photo: free,
    and exactly the 3D's layout."""
    from ml.vision.product_to_3d import no_spend   # here: keeps the render node light to import

    if no_spend():
        return None, None
    fal_key, gemini_key = os.environ.get("FAL_KEY"), os.environ.get("GEMINI_API_KEY")
    names = rt.product_names()
    renderer = (lambda pasted, guide, refs, prompt: rt.fal_render(pasted, refs, prompt, fal_key)) if fal_key else None
    checker = (lambda guide, img, boxes: rt.gemini_check(guide, img, boxes, names, gemini_key)) if gemini_key else None
    return renderer, checker


def best_photo(room: Room) -> tuple[Photo, Image.Image, list[rt.ItemBox]] | None:
    """The readable photo that shows the most items, with its item boxes."""
    best = None
    for photo in room.photos:
        try:
            img = Image.open(photo_path(photo)).convert("RGB")
        except OSError:
            continue
        boxes = rt.project_items(room.room, room.items, photo.wall, img.size, photo.corners)
        if best is None or len(boxes) > len(best[2]):
            best = (photo, img, boxes)
    return best


def save(room_id: str, image: Image.Image, n: int, meta: dict | None = None) -> tuple[str, str]:
    """meta: written next to the image as <rid>.json (see view_meta), not in the Room state."""
    rid = f"r_{n}"
    folder = renders_dir() / room_id
    folder.mkdir(parents=True, exist_ok=True)
    image.save(folder / f"{rid}.png")
    if meta is not None:
        (folder / f"{rid}.json").write_text(json.dumps(meta))
    return rid, f"/renders/{room_id}/{rid}.png"


def renders_show_design(room: Room) -> bool:
    """Every photographed wall already has a render of the design as it is now (its saved layout matches
    the placed items): a second request for the same design (the tab opened again while the first was
    still running) is answered with these, never paid for again."""
    newest_photo = {p.wall: p.id for p in room.photos}
    newest_render: dict[str, str] = {}
    by_photo = {p.id: p.wall for p in room.photos}
    for r in room.renders:
        if by_photo.get(r.source_photo):
            newest_render[by_photo[r.source_photo]] = r.id
    if not newest_photo or set(newest_render) != set(newest_photo):
        return False
    layout = [[i.product_id, i.x_cm, i.y_cm, i.rotation_deg or 0] for i in room.items if i.is_placed]
    for rid in newest_render.values():
        path = renders_dir() / room.id / f"{rid}.json"
        if not path.exists():
            return False
        saved = json.loads(path.read_text()).get("layout") or []
        if len(saved) != len(layout) or any(
                a[0] != b[0] or abs(a[1] - b[1]) > 0.5 or abs(a[2] - b[2]) > 0.5 or abs(a[3] - b[3]) > 0.5
                for a, b in zip(saved, layout)):
            return False
    return True


def view_meta(room: Room, photo: Photo, img: Image.Image) -> dict:
    """What the walk-around 3D needs to paint this render back onto the 3D: the camera it was taken
    from (rt.camera_json) and the layout it shows (product id, x, y, rotation of every placed item), so a
    render of an older design is never painted onto a new one."""
    cam = rt.camera(photo.wall, room.room, img.size, photo.corners)
    layout = [[i.product_id, i.x_cm, i.y_cm, i.rotation_deg or 0] for i in room.items if i.is_placed]
    return {"camera": rt.camera_json(cam, img.size), "layout": layout}


WALL_ORDER = ("north", "east", "south", "west")   # the 360 view turns this way


def _render_photo(room: Room, photo: Photo, img: Image.Image, renderer, checker) -> tuple[Image.Image, bool, str]:
    """One realistic photo of one wall: (image, verified, what happened). The furniture this wall's camera
    sees is drawn from its 3D models in the solver's places, the windows get curtains, then the image
    model makes it real; if it moves or turns a big piece twice, the exact drawing is kept instead."""
    boxes = rt.project_items(room.room, room.items, photo.wall, img.size, photo.corners)[: rt.MAX_ITEMS_IN_PROMPT]
    guide = rt.guide_image(img, boxes)
    pasted = rt.composite_render(img, boxes, room.room, photo.wall, photo.corners, room.openings)
    result, verified, tries = None, False, 0
    missing: list[int] = []
    best: tuple[int, Image.Image] | None = None     # the realistic try with the fewest problems (no added furniture)
    if renderer is not None:
        names = rt.product_names()
        # pieces drawn from a real 3D model get no product photo: the studio photo's front angle made
        # the image model turn them (a bed seen from the side came back facing the camera)
        refs, photo_of = [], []
        for b in boxes:
            # product photos for pieces without a real 3D model (a stand-in box, or a pasted photo)
            ref = None if rt.piece_kind(b.item.product_id) == "model" else rt.product_image(b.item.product_id)
            if ref is not None:
                refs.append(ref)
            photo_of.append(len(refs) + 1 if ref is not None else None)
        cam = rt.camera(photo.wall, room.room, img.size, photo.corners)
        facings = [rt.facing(cam, b.item, b.base_cm) for b in boxes]
        for b, f in zip(boxes, facings):
            b.facing = f                       # the checker is told the same directions as the image model
        area = img.size[0] * img.size[1]
        big = {n for n, b in enumerate(boxes, start=1)
               if (b.box[2] - b.box[0]) * (b.box[3] - b.box[1]) >= SMALL_BOX * area}
        for tries in range(1, MAX_RETRIES + 1):
            prompt = rt.render_prompt(boxes, names, img.size, missing, facings, photo_of)
            try:
                candidate = renderer(pasted, guide, refs, prompt)
            except Exception:       # API down, quota, bad answer: try again, then fall back
                continue
            result = candidate
            if checker is None or not boxes:   # nothing to check (or with): keep the first render
                verified = not boxes
                break
            try:
                ok, found_missing = checker(guide, candidate, boxes)
                # small pieces are hard to see: they never fail it; added furniture (a second bed) always does
                missing = [n for n in found_missing if n in big or n == rt.EXTRA]
                passed = ok or (bool(found_missing) and not missing)
            except Exception:       # checker down: keep the render, count it as not verified
                passed, missing = False, []
            if passed:
                verified = True
                break
            if rt.EXTRA not in missing and (best is None or len(missing) < best[0]):
                best = (len(missing), candidate)

    # not checked as right: the realistic try with the fewest problems is kept (a piece a little off its spot
    # still looks real); only when every try added furniture (a second bed) is the exact 3D drawing shown
    fell_back = result is not None and not verified and checker is not None and bool(missing) and best is None
    if not verified and best is not None:
        result = best[1]
    if fell_back:
        result = None
    simple = result is None
    if simple:
        result = pasted
    if fell_back:
        text = (f"The image model added furniture in {tries} tries, so this is the exact preview "
                f"of your design: {len(boxes)} items drawn from their 3D models in your {photo.wall} wall photo.")
    elif simple:
        text = f"Made a simple preview of {len(boxes)} items in your {photo.wall} wall photo."
    elif verified:
        text = f"Rendered {len(boxes)} items in your {photo.wall} wall photo and checked the layout."
    else:
        text = (f"Rendered your room after {tries} tries; some items may sit off their spot."
                if checker else f"Rendered {len(boxes)} items in your {photo.wall} wall photo (not checked).")
    return result, verified, text


# The 360 render waits on the screen: past this, a second try is made only if a wall got added furniture.
RETRY_BUDGET_S = 90.0


def _render_grid(room: Room, shots: list[tuple[Photo, Image.Image]], renderer, checker) -> list[tuple[Image.Image, bool]]:
    """Every wall's realistic photo from ONE image call: the walls' drawings go in a 2 x 2 grid
    (rt.make_grid), so it costs one image instead of one per wall, and the image model sees the whole room
    at once, so the same bed and wardrobe come out the same on every wall. Each wall is checked on its own;
    if one fails, the whole grid is tried once more, and the better whole grid is kept (walls never mixed).
    Returns (image, verified) per wall, in the order of shots."""
    names = rt.product_names()
    walls, boxes_all, guides, pasted, facings, bigs = [], [], [], [], [], []
    refs, ref_of, photo_of = [], {}, []
    for photo, img in shots:
        boxes = rt.project_items(room.room, room.items, photo.wall, img.size, photo.corners)[: rt.MAX_ITEMS_IN_PROMPT]
        cam = rt.camera(photo.wall, room.room, img.size, photo.corners)
        turns = [rt.facing(cam, b.item, b.base_cm) for b in boxes]
        for b, f in zip(boxes, turns):
            b.facing = f
        numbers = []
        for b in boxes:                       # product photos only for pieces without a real 3D model, each once
            pid = b.item.product_id
            if pid not in ref_of:
                ref = None if rt.piece_kind(pid) == "model" else rt.product_image(pid)
                if ref is not None:
                    refs.append(ref)
                ref_of[pid] = len(refs) + 1 if ref is not None else None
            numbers.append(ref_of[pid])
        area = img.size[0] * img.size[1]
        walls.append(photo.wall)
        boxes_all.append(boxes)
        guides.append(rt.guide_image(img, boxes))
        pasted.append(rt.composite_render(img, boxes, room.room, photo.wall, photo.corners, room.openings))
        facings.append(turns)
        photo_of.append(numbers)
        bigs.append({n for n, b in enumerate(boxes, start=1)
                     if (b.box[2] - b.box[0]) * (b.box[3] - b.box[1]) >= SMALL_BOX * area})

    tile = rt.grid_tile(pasted[0])
    grid = rt.make_grid(pasted, tile)
    sizes = [p.size for p in pasted]
    n = len(shots)
    # one try = one whole grid: its walls are kept together (never one wall from another try), so the same
    # bed and wardrobe show on every wall. The try with the fewest walls that got added furniture, then the
    # fewest problems, is kept.
    best: tuple[tuple[int, int], list[Image.Image], list[bool], list[bool]] | None = None
    started = time.monotonic()
    missing: list[list[int]] = [[] for _ in range(n)]
    for _ in range(MAX_RETRIES):
        prompt = rt.grid_prompt(walls, boxes_all, names, sizes, facings, photo_of, missing)
        try:
            out = renderer(grid, None, refs, prompt)
        except Exception:       # API down, quota, bad answer: try again, then the drawings
            continue
        parts = rt.split_grid(out, n, tile, sizes)
        passed, added = [True] * n, [False] * n
        missing = [[] for _ in range(n)]

        def check(k: int):
            if checker is None or not boxes_all[k]:
                return checker is not None, []
            try:
                ok, found = checker(guides[k], parts[k], boxes_all[k])
                gone = [m for m in found if m in bigs[k] or m == rt.EXTRA]
                return ok or (bool(found) and not gone), gone
            except Exception:   # checker down: keep it, not verified
                return False, []

        with ThreadPoolExecutor(max_workers=n) as pool:          # the walls are checked side by side
            for k, (ok_k, gone) in enumerate(pool.map(check, range(n))):
                passed[k], missing[k] = ok_k, gone
                added[k] = rt.EXTRA in gone
        score = (sum(added), sum(len(m) for m in missing))
        if best is None or score < best[0]:
            best = (score, parts, passed, added)
        if checker is None or all(passed):
            break
        if time.monotonic() - started > RETRY_BUDGET_S and not any(added):
            break               # slow already: a second try only for added furniture (a second bed)
    if best is None:            # no image came back: the exact drawings
        return [(p, False) for p in pasted]
    _, parts, passed, added = best
    # a wall that got added furniture (a second bed) in the kept try shows its exact 3D drawing
    return [(pasted[k], False) if added[k] else (parts[k], passed[k]) for k in range(n)]


def wall_photos(room: Room) -> list[tuple[Photo, Image.Image]]:
    """One readable photo per wall (the newest), in 360 order: north, east, south, west."""
    by_wall: dict[str, tuple[Photo, Image.Image]] = {}
    for photo in room.photos:
        try:
            by_wall[photo.wall] = (photo, Image.open(photo_path(photo)).convert("RGB"))
        except OSError:
            continue
    return [by_wall[w] for w in WALL_ORDER if w in by_wall]


def render(state: GraphState, models: tuple[Renderer | None, Checker | None] | None = None,
           all_walls: bool = False) -> dict:
    """Reads: photos, items. Writes: renders.

    models: (renderer, checker). None = Gemini if GEMINI_API_KEY is set; (None, None) = offline composite.
    all_walls: one realistic photo per wall photo (up to 4, for the 360 view), all from one image call
    (_render_grid);
    else one photo, of the wall that shows the most furniture.
    """
    room = state["room"]
    if models is None and not all_walls:
        # the design graph's own run (after the solver, and after every edit): no image call and no new render.
        # The realistic photos are made once per design by the Realistic photo tab (POST /render?all_walls=true,
        # one call for every wall); a photo here as well was paid for twice and showed the old one-wall look.
        return node_update(NODE, room, events=[step(NODE, LABEL, fit(
            "The realistic photos of every wall are made on the Realistic photo tab."))])
    renderer, checker = models if models is not None else default_models()

    def done(text: str, **fields) -> dict:
        return node_update(NODE, room, events=[step(NODE, LABEL, fit(text))], **fields)

    if not any(i.is_placed for i in room.items):
        return done("No furniture placed yet, so there is nothing to render.")
    if all_walls:
        shots = wall_photos(room)
        if not shots:
            return done("No room photo to render into. Add a photo of a wall.")
        if renderer is not None and len(shots) > 1:
            made = _render_grid(room, shots, renderer, checker)          # one image call for every wall
        else:
            with ThreadPoolExecutor(max_workers=len(shots)) as pool:
                made = [(image, ok) for image, ok, _ in
                        pool.map(lambda pi: _render_photo(room, pi[0], pi[1], renderer, checker), shots)]
        new = []
        for k, ((photo, _), (image, verified)) in enumerate(zip(shots, made)):
            rid, url = save(room.id, image, len(room.renders) + 1 + k, view_meta(room, photo, shots[k][1]))
            new.append(Render(id=rid, url=url, source_photo=photo.id, verified=verified))
        walls = ", ".join(p.wall for p, _ in shots)
        sides = "1 side" if len(shots) == 1 else f"{len(shots)} sides"
        return done(f"Rendered your room from {sides} ({walls}).", renders=[*room.renders, *new])

    picked = best_photo(room)
    if picked is None:
        return done("No room photo to render into. Add a photo of a wall.")
    photo, img, boxes = picked
    if not boxes:
        return done(f"None of the furniture is visible from the {photo.wall} wall photo.")
    image, verified, text = _render_photo(room, photo, img, renderer, checker)
    rid, url = save(room.id, image, len(room.renders) + 1, view_meta(room, photo, img))
    new = Render(id=rid, url=url, source_photo=photo.id, verified=verified)
    return done(text, renders=[*room.renders, new])
