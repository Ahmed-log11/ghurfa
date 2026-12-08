"""
edits.py

Owner: Person 4 (Space)
Purpose: The Coordinator's edit requests, by rules (no LLM yet): read a free-text request,
build a proposal with the Solver, and leave it for the user to confirm.
Reads (Room state): everything
Writes (Room state): nothing here. The /edit/confirm route applies a confirmed proposal with
apply_changes() (items and checks, the Solver's fields).

Kinds of edit (Arabic or English):
    move      "حرّك السرير للجدار الشمالي", "move the bed to the window wall"
    remove    "شيل الأباجورة", "remove the lamp"
    add       "أضف مكتب", "add a rug"
    cheaper   "سرير أرخص", "cheaper sofa", "أرخص" (the most expensive piece)
    bigger    "دولاب أكبر", "bigger bed"
    smaller   "سرير أصغر", "smaller sofa"
    another   "بدّل السرير", "سرير ثاني", "another sofa" (the next product in matching's ranking,
              within what is left of the budget; same size class first)
    cozy      "أبيها أدفى", "make it cozier" (adds a rug, then a floor lamp)
    space     "كبّر الممر", "more space" (re-arranges, or takes out a small piece)

Every proposal is solved for real before it is shown: sizes and prices come only from the
catalog and the Room, the reply says whether every rule passes, and nothing changes until
the user confirms. A user-owned piece (intake.keep_items) is never removed or swapped.
Product sizes are never changed: "bigger" means another real product.

The changes use ProposedChange from backend/graph/guardrails.py (the team's shape), so the
/edit route can hold them in a ChangeGate. apply_changes() turns accepted changes into the
new Room: sizes and prices from the catalog, positions from the changes, checks re-run.
Which product (cheaper / bigger / smaller / add / cozy) is chosen with Shaden's matching
(backend/tools/matching.py: room type, fits the room's size limits, verified, ranked by the
Style DNA then price); "cheaper" also keeps her budget rule of at least one shared style
(backend/tools/budget.py). What stays ours: the size rules of each kind (a double bed stays
double), the Solver check of every candidate, the proposal and the ChangeGate.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

from backend.graph.guardrails import ProposedChange
from backend.graph.state import update_room
from backend.schemas.room import Room
from backend.tools.catalog import Catalog, Product
from backend.tools.matching import match
from backend.tools.solver.placement import Ctx, Geo, solve
from backend.tools.solver.rules import check, hard_penalty, to_checks

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "data" / "catalog" / "products.csv"
MOCK_CATALOG = ROOT / "data" / "catalog" / "mock_products.csv"
MAX_TRIES = 3          # products or positions tried per request (docs/API.md: loops stop after 3)
WALL_STEP_CM = 10.0
WALL_GAP_CM = 1.0
MOVE_TRIES = 5         # spots along the wall tried for a "move" (centre, then spread to both ends)

# Longer / more specific words first: "سجادة صلاة" before "سجادة", "طاولة تلفزيون" before "طاولة".
CATEGORY_WORDS: list[tuple[str, list[str]]] = [
    ("prayer_mat", ["سجادة صلاة", "سجادة الصلاة", "prayer mat"]),
    ("tv_unit", ["طاولة تلفزيون", "طاولة التلفزيون", "طاولة تلفاز", "تلفزيون", "تلفاز", "tv unit", "tv"]),
    ("nightstand", ["طاولة سرير", "طاولة جانبية", "كومودينو", "كوميدينو", "كومدينو", "nightstands", "nightstand", "bedside table"]),
    ("desk_chair", ["كرسي مكتب", "كرسي", "كراسي", "desk chair", "chairs", "chair"]),
    ("desk", ["مكتب", "مكاتب", "desks", "desk"]),
    ("bed", ["سرير", "سراير", "أسرة", "beds", "bed"]),
    ("wardrobe", ["دولاب", "دواليب", "خزانة", "خزائن", "wardrobes", "wardrobe", "closets", "closet"]),
    ("sofa", ["كنبة", "كنب", "جلسة", "أريكة", "اريكة", "أرائك", "sofas", "sofa", "couches", "couch"]),
    ("table", ["طاولة", "طاولات", "tables", "table"]),
    ("rug", ["سجادة", "سجاد", "زولية", "زوالي", "rugs", "rug", "carpets", "carpet"]),
    ("lighting", ["أباجورة", "اباجورة", "أباجورات", "لمبة", "لمبات", "إضاءة", "اضاءة", "مصباح", "مصابيح", "lamps", "lamp", "lights", "light"]),
    ("decor", ["لوحة", "مراية", "مرآة", "مزهرية", "ديكور", "decor", "mirror", "vase", "painting"]),
]
ACTION_WORDS: list[tuple[str, list[str]]] = [
    ("space", ["الممر", "ممر", "مساحة أكبر", "مساحه اكبر", "وسع", "وسّع", "walkway", "more space", "more room"]),
    ("cheaper", ["أرخص", "ارخص", "cheaper", "less expensive"]),
    ("bigger", ["أكبر", "اكبر", "bigger", "larger"]),
    ("smaller", ["أصغر", "اصغر", "smaller"]),
    ("cozy", ["أدفى", "ادفى", "أدفأ", "ادفا", "دافي", "دفا", "cozier", "cosier", "cozy", "warmer"]),
    ("remove", ["شيل", "احذف", "أزل", "ازل", "بدون", "remove", "delete", "take out", "without"]),
    ("add", ["أضف", "اضف", "ضيف", "زد", "أبي", "ابي", "add", "i want", "put a"]),
    ("move", ["حرك", "حرّك", "انقل", "ودّ", "ود ", "move", "put the", "place the"]),
]
# "Swap the bed" / "another sofa": the user wants a different product, no direction (Shaden's request).
ANOTHER_WORDS = ["خيار ثاني", "خيار آخر", "خيار اخر", "غيره", "ثاني", "ثانية", "آخر", "اخر", "أخرى", "اخرى",
                 "بدّل", "بدل", "استبدل", "another", "other option", "different", "something else", "replace", "swap"]
# An explicit "add" keeps "add another rug" an add (not a swap).
ADD_VERBS = ["أضف", "اضف", "ضيف", "زد", "add", "put a"]
# "Change the wardrobe" says which piece but not which way: the rules ask instead of guessing.
CHANGE_WORDS = ["غيّر", "غير", "بدّل", "بدل", "استبدل", "change", "replace", "swap"]
WALL_WORDS: list[tuple[str, list[str]]] = [
    ("window", ["الشباك", "شباك", "النافذة", "نافذة", "window"]),
    ("door", ["الباب", "باب", "door"]),
    ("north", ["الشمال", "شمال", "north"]),
    ("south", ["الجنوب", "جنوب", "south"]),
    ("east", ["الشرق", "شرق", "east"]),
    ("west", ["الغرب", "غرب", "west"]),
]
ROTATION = {"north": 0.0, "east": 90.0, "south": 180.0, "west": 270.0}  # back of the piece to that wall
COZY_ADDS = ("rug", "lighting")
SIMILAR = 0.15         # "cheaper" keeps the size: width and depth within 15% (a double bed stays double)
TYPICAL = (0.5, 1.5)   # "add": products from half to 1.5 times the catalog's typical size for the category
SPACE_DROPS = ("decor", "lighting", "table", "desk_chair")  # small pieces, first taken out for space


# ------------------------------------------------------------------------- reading the request


def _has(text: str, word: str) -> bool:
    if re.fullmatch(r"[a-z ]+", word):
        return re.search(rf"\b{re.escape(word.strip())}\b", text) is not None
    return word in text


def _first(text: str, table) -> str | None:
    # The first word in the text wins; at the same place the longer one ("طاولة تلفاز" over "طاولة").
    hits = [(text.find(w) if not re.fullmatch(r"[a-z ]+", w) else
             (m.start() if (m := re.search(rf"\b{re.escape(w.strip())}\b", text)) else -1), -len(w), key)
            for key, words in table for w in words if _has(text, w)]
    return min(hits)[2] if hits else None


@dataclass
class EditRequest:
    kind: str
    category: str | None = None
    wall: str | None = None
    product_id: str | None = None  # "swap": the exact catalog product the user chose
    index: int | None = None  # "remove" / "another": the exact piece (place in room.items) the user picked on screen 6


def parse_edit(message: str) -> EditRequest | None:
    """Free text -> what kind of edit, on which category, to which wall. None if unclear."""
    t = " ".join(message.lower().split())
    kind = next((k for k, words in ACTION_WORDS if any(_has(t, w) for w in words)), None)
    category = _first(t, CATEGORY_WORDS)
    wall = _first(t, WALL_WORDS)
    if (kind is None or kind == "add") and category and wall:
        kind = "move"  # "السرير على جدار الشباك", "ابي السرير جنب الشباك"
    elif (kind is None or kind == "add") and category and any(_has(t, w) for w in ANOTHER_WORDS) \
            and not any(_has(t, w) for w in ADD_VERBS):
        kind = "another"  # "بدّل السرير", "ابي سرير ثاني", "swap the sofa for another one"
    elif kind in (None, "add") and category and any(_has(t, w) for w in CHANGE_WORDS):
        kind = "change"  # "غيّر الدولاب", "ابي اغير السرير": cheaper, bigger or smaller? ask
    if kind == "add" and category is None:
        return None
    if kind == "move" and (category is None or wall is None):
        return None
    if kind == "remove" and category is None:
        return None
    if kind in ("bigger", "smaller", "another") and category is None:
        return None
    return EditRequest(kind, category, wall) if kind else None


# ------------------------------------------------------------------------- catalog


def load_catalog(path: Path | None = None) -> list[dict]:
    """Catalog rows as item-ready dicts. products.csv when it has rows, else the mock catalog."""
    if path is None:
        path = CATALOG
        with CATALOG.open(encoding="utf-8-sig") as f:
            if sum(1 for _ in f) <= 1:
                path = MOCK_CATALOG
    out = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            try:
                out.append({
                    "product_id": r["product_id"], "category": r["category"], "name": r.get("name", ""),
                    "w_cm": float(r["width_cm"]), "d_cm": float(r["depth_cm"]), "h_cm": float(r["height_cm"]),
                    "price_sar": float(r["price_sar"]), "room_type": r.get("room_type") or "both",
                    "style_tags": [t for t in (r.get("style_tags") or "").split(";") if t],
                })
            except (KeyError, ValueError):
                continue  # incomplete row: catalog_check reports it
    return out


# ------------------------------------------------------------------------- proposals


@dataclass
class Proposal:
    kind: str
    reply: str
    changes: list[ProposedChange] = field(default_factory=list)
    room: Room | None = None  # the proposed room, solved (a preview); None when nothing to confirm
    all_rules_pass: bool = False

    @property
    def requires_confirmation(self) -> bool:
        return self.room is not None


def _owned(room: dict) -> set[int]:
    keep = (room.get("intake") or {}).get("keep_items") or []
    return {i for i, it in enumerate(room["items"])
            if i in keep or it["product_id"] in keep}


def _walkway(res: dict) -> float | None:
    return next((o.measured_cm for o in res["outcomes"] if o.id == "walkway_min_60"), None)


def _solve(room: dict, pinned=()) -> dict:
    return solve(room, pinned=frozenset(pinned), diagnose_failures=False)


def _solve_keeping_others(room: dict, changed: set[int]) -> dict:
    """Keep every other placed piece where it is; if that fails, re-arrange the room."""
    keep = {i for i, it in enumerate(room["items"]) if i not in changed and it.get("x_cm") is not None}
    res = _solve(room, keep)
    if not res["room"]["checks"]["all_rules_pass"] and keep:
        again = _solve(room)
        if again["room"]["checks"]["all_rules_pass"] or len(again["room"]["checks"]["failed"]) < len(res["room"]["checks"]["failed"]):
            res = again
    return res


def _pose(b: dict) -> dict:
    return {"x_cm": b["x_cm"], "y_cm": b["y_cm"], "rotation_deg": b["rotation_deg"] % 360}


def _moves(before: dict, after: dict, skip: str | None = None) -> list[ProposedChange]:
    """A move for every piece that changed place. Pieces with the same product_id are applied
    in order (apply_changes), so when one of them moved, all of them are listed."""
    pose = lambda it: (it.get("x_cm"), it.get("y_cm"), it.get("rotation_deg"))  # noqa: E731
    moved = {b["product_id"] for a, b in zip(before["items"], after["items"]) if pose(a) != pose(b)}
    return [ProposedChange(op="move", product_id=b["product_id"], **_pose(b))
            for b in after["items"] if b["product_id"] in moved and b["product_id"] != skip]


def _to_room(room: Room, res: dict) -> Room:
    placed = res["room"]
    return update_room(room, "solver", items=placed["items"], checks=placed["checks"])


def _status(res: dict) -> str:
    checks = res["room"]["checks"]
    walk = _walkway(res)
    walk_txt = f" Narrowest walkway {walk:.0f} cm." if walk is not None else ""
    if checks["all_rules_pass"]:
        return f"Every design rule passes.{walk_txt}"
    return f"But these rules fail: {', '.join(checks['failed'])}.{walk_txt}"


def _name(cat: str) -> str:
    return cat.replace("_", " ")


def _index(room: dict, cat: str, movable_only: bool = False) -> int | None:
    owned = _owned(room) if movable_only else set()
    idx = [i for i, it in enumerate(room["items"]) if it["category"] == cat and i not in owned]
    return idx[-1] if idx else None


def _piece(room: dict, req: EditRequest) -> int | None:
    """The piece a request acts on: the one the user picked (req.index) when it is that category,
    else the last of the category (a request in words names a category, not a piece)."""
    i = req.index
    if i is not None and 0 <= i < len(room["items"]) and room["items"][i]["category"] == req.category:
        return i
    return _index(room, req.category)


def _item_from(product: dict, reason: str) -> dict:
    return {"product_id": product["product_id"], "category": product["category"], "x_cm": None, "y_cm": None,
            "rotation_deg": None, "w_cm": product["w_cm"], "d_cm": product["d_cm"], "h_cm": product["h_cm"],
            "price_sar": product["price_sar"], "reason": reason}


# --- the product pick: Shaden's matching ----------------------------------------------

_catalogs: dict[int, tuple[int, list[dict], Catalog]] = {}


def _product(row: dict) -> Product:
    """A catalog row (load_catalog) as Shaden's Product. Only what matching reads matters;
    columns the rows do not carry get a placeholder."""
    return Product.model_validate({
        "product_id": row["product_id"], "name": row.get("name") or row["product_id"], "category": row["category"],
        "store": row.get("store") or "-", "width_cm": row["w_cm"], "depth_cm": row["d_cm"],
        "height_cm": row["h_cm"], "price_sar": row["price_sar"], "url": row.get("url") or "-",
        "image_file": row.get("image_file") or "-", "style_tags": row.get("style_tags") or ["minimal"],
        "added_by": "-", "verified": True, "room_type": row.get("room_type") or "both"})


def _catalog_of(rows: list[dict]) -> Catalog:
    """The same rows as a Catalog for matching (kept while the list is unchanged)."""
    hit = _catalogs.get(id(rows))
    if hit is not None and hit[0] == len(rows) and hit[1] is rows:
        return hit[2]
    cat = Catalog([_product(r) for r in rows], Path("edits"))
    if len(_catalogs) > 8:
        _catalogs.clear()
    _catalogs[id(rows)] = (len(rows), rows, cat)
    return cat


def _ranked(catalog: list[dict], room: Room, cat: str, *, max_price_sar: float | None = None,
            exclude: tuple[str, ...] = ()) -> list[dict]:
    """Candidates for one category, best first, from Shaden's match(): suits the room type,
    fits the room's size limits, under the price, ranked by the room's style then price."""
    res = match(room, cat, max_price_sar=max_price_sar, exclude_ids=exclude, include_unverified=True,
                limit=len(catalog), catalog=_catalog_of(catalog))
    by_id = {p["product_id"]: p for p in catalog}
    return [by_id[c.product_id] for c in res.candidates if c.product_id in by_id]


def _candidates(catalog, room: Room, cat: str) -> list[dict]:
    return _ranked(catalog, room, cat)


def _area(p: dict) -> float:
    return p["w_cm"] * p["d_cm"]


def _similar(p: dict, cur: dict) -> bool:
    """Same size class: width and depth each within SIMILAR of the current piece."""
    return all(abs(p[k] - cur[k]) <= SIMILAR * cur[k] for k in ("w_cm", "d_cm"))


def _fits_inside(p: dict, cur: dict) -> bool:
    """No wider and no deeper than cur, and smaller in at least one."""
    return p["w_cm"] <= cur["w_cm"] and p["d_cm"] <= cur["d_cm"] and _area(p) < _area(cur)


def _typical_first(cands: list[dict], room: Room) -> list[dict]:
    """For "add": only sizes usual for this category in the catalog (half to 1.5 times the
    median footprint), in matching's order (the room's style, then price)."""
    areas = sorted(_area(p) for p in cands)
    median = areas[len(areas) // 2]
    lo, hi = TYPICAL[0] * median, TYPICAL[1] * median
    return [p for p in cands if lo <= _area(p) <= hi] or cands


# --- each kind -----------------------------------------------------------------------


def _move(room: Room, d: dict, req: EditRequest) -> Proposal:
    i = _index(d, req.category)
    if i is None:
        return Proposal("move", f"There is no {_name(req.category)} in your room.")
    wall = req.wall
    if wall in ("window", "door"):
        ops = [o for o in d["openings"] if o["kind"] == wall]
        if not ops:
            return Proposal("move", f"Your room has no {wall}.")
        wall = ops[0]["wall"]
    it = d["items"][i]
    W, L = d["room"]["width_cm"], d["room"]["length_cm"]
    along = W if wall in ("north", "south") else L
    w, dep = it["w_cm"], it["d_cm"]
    if w > along:
        return Proposal("move", f"The {_name(it['category'])} ({w:.0f} cm) is longer than the {wall} wall ({along:.0f} cm).")
    # positions along the wall, centre first; keep those where the piece alone breaks no rule
    offs = [along / 2 - w / 2]
    k = 1
    while len(offs) < 60:
        for s in (-1, 1):
            o = along / 2 - w / 2 + s * k * WALL_STEP_CM
            if WALL_GAP_CM <= o <= along - w - WALL_GAP_CM:
                offs.append(o)
        k += 1
        if k * WALL_STEP_CM > along:
            break
    ctx = Ctx(d)
    poses = []
    for o in offs:
        c = o + w / 2
        back = dep / 2 + WALL_GAP_CM  # a hair off the wall, so rounding never puts it outside the room
        pose = {"north": (c, back), "south": (c, L - back), "west": (back, c), "east": (W - back, c)}[wall]
        pose = (*pose, ROTATION[wall])
        layout = [None] * len(d["items"])
        layout[i] = pose
        if hard_penalty(Geo(ctx, layout, partial=True)) <= 1e-9:
            poses.append(pose)
    if not poses:
        return Proposal("move", f"The {_name(it['category'])} cannot stand on the {wall} wall: it would break "
                                f"a rule there (door, window or clearance).")
    # try spots spread along the wall (centre first), keep the first where every rule passes
    picks = [poses[0]] + [poses[round(k * (len(poses) - 1) / (MOVE_TRIES - 2))] for k in range(MOVE_TRIES - 1)]
    tried, best = set(), None
    for x, y, rot in picks:
        if (x, y) in tried:
            continue
        tried.add((x, y))
        trial = dict(d, items=[dict(x_) for x_ in d["items"]])
        trial["items"][i].update(x_cm=round(x, 1), y_cm=round(y, 1), rotation_deg=rot)
        res = _solve(trial, {i} | _owned(d))
        if best is None or len(res["room"]["checks"]["failed"]) < len(best["room"]["checks"]["failed"]):
            best = res
        if res["room"]["checks"]["all_rules_pass"]:
            break
    name = _name(it["category"])
    if not best["room"]["checks"]["all_rules_pass"]:
        return Proposal("move", f"The {name} does not fit on the {wall} wall with your other pieces "
                                f"({', '.join(best['room']['checks']['failed'])}). I kept it where it is.")
    reply = f"Moved the {name} to the {wall} wall. {_status(best)}"
    return Proposal("move", reply, _moves(d, best["room"]), _to_room(room, best), True)


def _remove(room: Room, d: dict, req: EditRequest) -> Proposal:
    i = _piece(d, req)
    if i is None:
        return Proposal("remove", f"There is no {_name(req.category)} in your room.")
    if i in _owned(d):
        return Proposal("remove", f"The {_name(req.category)} is one of your own pieces: I keep it.")
    pid = d["items"][i]["product_id"]
    trial = dict(d, items=[x for k, x in enumerate(d["items"]) if k != i])
    res = _solve_keeping_others(trial, set())
    changes = [ProposedChange(op="remove", product_id=pid)] + _moves(trial, res["room"])
    reply = f"Took out the {_name(req.category)}. {_status(res)}"
    return Proposal("remove", reply, changes, _to_room(room, res), res["room"]["checks"]["all_rules_pass"])


def _add(room: Room, d: dict, cat: str, catalog, kind: str = "add", reason: str = "Added on your request") -> Proposal:
    cands = _candidates(catalog, room, cat)
    if not cands:
        return Proposal(kind, f"The catalog has no {_name(cat)} for this room.")
    best = None
    for p in _typical_first(cands, room)[:MAX_TRIES]:
        trial = dict(d, items=d["items"] + [_item_from(p, reason)])
        res = _solve_keeping_others(trial, {len(d["items"])})
        if res["room"]["checks"]["all_rules_pass"]:
            best = (p, res)
            break
    if best is None:
        return Proposal(kind, f"No {_name(cat)} in the catalog fits next to your other pieces.")
    p, res = best
    new = res["room"]["items"][-1]
    changes = [ProposedChange(op="add", product_id=p["product_id"], **_pose(new))] + \
        _moves(d, dict(res["room"], items=res["room"]["items"][:-1]))
    reply = f"Added a {_name(cat)} ({p['w_cm']:.0f} x {p['d_cm']:.0f} cm, {p['price_sar']:.0f} SAR). {_status(res)}"
    return Proposal(kind, reply, changes, _to_room(room, res), True)


def _swap(room: Room, d: dict, req: EditRequest, catalog) -> Proposal:
    cat = req.category
    owned = _owned(d)
    if cat is None:  # "cheaper" alone: the most expensive piece that is not the user's own
        movable = [i for i in range(len(d["items"])) if i not in owned]
        if not movable:
            return Proposal(req.kind, "Every piece is one of your own: I keep them.")
        i = max(movable, key=lambda k: d["items"][k]["price_sar"])
        cat = d["items"][i]["category"]
    else:
        i = _index(d, cat)
        if i is None:
            return Proposal(req.kind, f"There is no {_name(cat)} in your room.")
        if i in owned:
            return Proposal(req.kind, f"The {_name(cat)} is one of your own pieces: I keep it.")
    cur = d["items"][i]
    tags = set(next((p["style_tags"] for p in catalog if p["product_id"] == cur["product_id"]), []))
    size = f"{cur['w_cm']:.0f} x {cur['d_cm']:.0f} cm"
    if req.kind == "cheaper":
        # Shaden's budget rule: cheaper, at least one shared style; ours: the same size class
        pool = [p for p in _ranked(catalog, room, cat, max_price_sar=cur["price_sar"] - 0.01,
                                   exclude=(cur["product_id"],))
                if _similar(p, cur) and (not tags or tags & set(p["style_tags"]))]
        none = f"The catalog has no cheaper {_name(cat)} of about the same size ({size})."
    else:
        pool = _ranked(catalog, room, cat, exclude=(cur["product_id"],))
        order = {p["product_id"]: k for k, p in enumerate(pool)}  # matching's rank breaks ties
        if req.kind == "bigger":  # no narrower and no shallower: the next size up first
            pool = sorted((p for p in pool if _fits_inside(cur, p)), key=lambda p: (_area(p), order[p["product_id"]]))
            none = f"The catalog has no bigger {_name(cat)} than the one you have ({size})."
        else:  # smaller: no wider and no deeper: the next size down first
            pool = sorted((p for p in pool if _fits_inside(p, cur)), key=lambda p: (-_area(p), order[p["product_id"]]))
            none = f"The catalog has no smaller {_name(cat)} than the one you have ({size})."
    if not pool:
        return Proposal(req.kind, none)
    for p in pool[:MAX_TRIES]:
        trial = dict(d, items=[dict(x) for x in d["items"]])
        trial["items"][i] = _item_from(p, f"Swapped on your request: {req.kind}")
        res = _solve_keeping_others(trial, {i})
        if res["room"]["checks"]["all_rules_pass"]:
            diff = cur["price_sar"] - p["price_sar"]
            money = f"saves {diff:.0f} SAR" if diff > 0 else f"costs {-diff:.0f} SAR more" if diff < 0 else "same price"
            size = f"{p['w_cm']:.0f} x {p['d_cm']:.0f} cm"
            new = res["room"]["items"][i]
            changes = [ProposedChange(op="swap", product_id=cur["product_id"], new_product_id=p["product_id"],
                                      **_pose(new))] + _moves(trial, res["room"], skip=p["product_id"])
            reply = f"Swapped the {_name(cat)} for a {req.kind} one ({size}, {money}). {_status(res)}"
            return Proposal(req.kind, reply, changes, _to_room(room, res), True)
    return Proposal(req.kind, f"No {req.kind} {_name(cat)} in the catalog fits your room.")


def _swap_to(room: Room, d: dict, req: EditRequest, catalog) -> Proposal:
    """Swap a piece for one exact catalog product (e.g. one the user picked from a search)."""
    p = next((x for x in catalog if x["product_id"] == req.product_id), None)
    if p is None:
        return Proposal("swap", f"{req.product_id} is not in the catalog.")
    cat = req.category or p["category"]
    if p["category"] != cat:
        return Proposal("swap", f"{req.product_id} is a {_name(p['category'])}, not a {_name(cat)}.")
    if p["room_type"] not in (room.room.type, "both"):
        return Proposal("swap", f"That {_name(cat)} is not made for a {room.room.type}.")
    i = _index(d, cat)
    if i is None:  # nothing to swap: add it instead
        return _add_product(room, d, p, "swap")
    if i in _owned(d):
        return Proposal("swap", f"The {_name(cat)} is one of your own pieces: I keep it.")
    cur = d["items"][i]
    trial = dict(d, items=[dict(x) for x in d["items"]])
    trial["items"][i] = _item_from(p, "Chosen by you")
    res = _solve_keeping_others(trial, {i})
    if not res["room"]["checks"]["all_rules_pass"]:
        return Proposal("swap", f"That {_name(cat)} ({p['w_cm']:.0f} x {p['d_cm']:.0f} cm) does not fit your room "
                                f"({', '.join(res['room']['checks']['failed'])}). I kept yours.")
    diff = cur["price_sar"] - p["price_sar"]
    money = f"saves {diff:.0f} SAR" if diff > 0 else f"costs {-diff:.0f} SAR more" if diff < 0 else "same price"
    new = res["room"]["items"][i]
    changes = [ProposedChange(op="swap", product_id=cur["product_id"], new_product_id=p["product_id"], **_pose(new))] \
        + _moves(trial, res["room"], skip=p["product_id"])
    reply = (f"Swapped the {_name(cat)} for {p['name'] or p['product_id']} ({p['w_cm']:.0f} x {p['d_cm']:.0f} cm, "
             f"{money}). {_status(res)}")
    return Proposal("swap", reply, changes, _to_room(room, res), True)


def _another(room: Room, d: dict, req: EditRequest, catalog) -> Proposal:
    """Another product for a piece, no direction: the next one in matching's ranking (after the
    current piece, then from the top), within what is left of the budget; the same size class first,
    so a double bed stays double when the catalog has one. Solved like every swap."""
    cat = req.category
    i = _piece(d, req)
    if i is None:
        return Proposal("another", f"There is no {_name(cat)} in your room.")
    owned = _owned(d)
    if i in owned:
        return Proposal("another", f"The {_name(cat)} is one of your own pieces: I keep it.")
    cur = d["items"][i]
    limit = room.intake.budget_sar if room.intake else None
    others = sum(it["price_sar"] for k, it in enumerate(d["items"]) if k != i and k not in owned)
    max_price = None if limit is None else limit - others
    if max_price is not None and max_price <= 0:
        return Proposal("another", f"The other pieces already use your whole budget: no room for another {_name(cat)}.")
    ranked = _ranked(catalog, room, cat, max_price_sar=max_price)
    ids = [p["product_id"] for p in ranked]
    k = ids.index(cur["product_id"]) if cur["product_id"] in ids else -1
    order = [p for p in ranked[k + 1:] + ranked[:max(k, 0)] if p["product_id"] != cur["product_id"]]
    pool = [p for p in order if _similar(p, cur)] + [p for p in order if not _similar(p, cur)]
    if not pool:
        return Proposal("another", f"The catalog has no other {_name(cat)} within your budget.")
    for p in pool[:MAX_TRIES]:
        trial = dict(d, items=[dict(x) for x in d["items"]])
        trial["items"][i] = _item_from(p, "Swapped on your request: another option")
        res = _solve_keeping_others(trial, {i})
        if res["room"]["checks"]["all_rules_pass"]:
            diff = cur["price_sar"] - p["price_sar"]
            money = f"saves {diff:.0f} SAR" if diff > 0 else f"costs {-diff:.0f} SAR more" if diff < 0 else "same price"
            new = res["room"]["items"][i]
            changes = [ProposedChange(op="swap", product_id=cur["product_id"], new_product_id=p["product_id"],
                                      **_pose(new))] + _moves(trial, res["room"], skip=p["product_id"])
            reply = (f"Another {_name(cat)}: {p['name'] or p['product_id']} ({p['w_cm']:.0f} x {p['d_cm']:.0f} cm, "
                     f"{money}). {_status(res)}")
            return Proposal("another", reply, changes, _to_room(room, res), True)
    return Proposal("another", f"No other {_name(cat)} in the catalog fits your room.")


def _add_product(room: Room, d: dict, p: dict, kind: str) -> Proposal:
    trial = dict(d, items=d["items"] + [_item_from(p, "Chosen by you")])
    res = _solve_keeping_others(trial, {len(d["items"])})
    if not res["room"]["checks"]["all_rules_pass"]:
        return Proposal(kind, f"That {_name(p['category'])} does not fit next to your other pieces.")
    new = res["room"]["items"][-1]
    changes = [ProposedChange(op="add", product_id=p["product_id"], **_pose(new))] + \
        _moves(d, dict(res["room"], items=res["room"]["items"][:-1]))
    reply = f"Added {p['name'] or p['product_id']} ({p['price_sar']:.0f} SAR). {_status(res)}"
    return Proposal(kind, reply, changes, _to_room(room, res), True)


def _cozy(room: Room, d: dict, catalog) -> Proposal:
    have = {it["category"] for it in d["items"]}
    for cat in COZY_ADDS:
        if cat not in have:
            p = _add(room, d, cat, catalog, "cozy", "Added to make the room cozier")
            if p.room is not None:
                return p
    return Proposal("cozy", "Your room already has a rug and a floor lamp. Try a warmer style in the Taste step.")


def _space(room: Room, d: dict) -> Proposal:
    base = _solve(d, _owned(d))
    now = _walkway(base) or 0.0
    best = None
    for seed in (1, 2):
        res = solve(d, pinned=frozenset(_owned(d)), seed=seed, diagnose_failures=False)
        w = _walkway(res) or 0.0
        if res["room"]["checks"]["all_rules_pass"] and w >= now + 5 and (best is None or w > _walkway(best)):
            best = res
    if best is not None:
        reply = f"Re-arranged the pieces: walkway {now:.0f} cm -> {_walkway(best):.0f} cm. {_status(best)}"
        return Proposal("space", reply, _moves(d, best["room"]), _to_room(room, best), True)
    owned = _owned(d)
    for cat in SPACE_DROPS:
        i = next((k for k, it in enumerate(d["items"]) if it["category"] == cat and k not in owned), None)
        if i is None:
            continue
        trial = dict(d, items=[x for k, x in enumerate(d["items"]) if k != i])
        res = _solve(trial, {k for k in range(len(trial["items"])) if trial["items"][k].get("x_cm") is not None})
        if res["room"]["checks"]["all_rules_pass"] and (_walkway(res) or 0) >= now + 5:
            changes = [ProposedChange(op="remove", product_id=d["items"][i]["product_id"])] + \
                _moves(trial, res["room"])
            reply = (f"Taking out the {_name(cat)} widens the walkway {now:.0f} cm -> {_walkway(res):.0f} cm. "
                     f"{_status(res)}")
            return Proposal("space", reply, changes, _to_room(room, res), True)
    return Proposal("space", f"The walkway is already as wide as this room allows ({now:.0f} cm).")


KINDS = ("move", "remove", "add", "cheaper", "bigger", "smaller", "another", "cozy", "space", "swap")
WALLS = ("north", "south", "east", "west", "window", "door")
HELP = ("I can move a piece to a wall, remove or add a piece, find a cheaper, bigger or smaller one, "
        "show another option for a piece, "
        "make the room cozier, or widen the walkway.")


def propose_edit(room: Room, message: str, catalog: list[dict] | None = None) -> Proposal:
    """A free-text edit request -> a solved proposal for the user to confirm (or a reply only)."""
    req = parse_edit(message)
    if req is None:
        return Proposal("unknown", f"I did not understand that. {HELP}")
    if req.kind == "change":
        name = _name(req.category)
        return Proposal("change", f"How should the {name} change: a cheaper, bigger or smaller {name}, "
                                  f"or move it to another wall?")
    return propose_request(room, req, catalog)


def propose_request(room: Room, req: EditRequest, catalog: list[dict] | None = None) -> Proposal:
    """An already understood request (from parse_edit, or from the Coordinator agent's tool call)."""
    if req.kind not in KINDS:
        return Proposal("unknown", f"I cannot do {req.kind!r}. {HELP}")
    needs_category = {"move", "remove", "add", "bigger", "smaller", "another"}
    if req.kind in needs_category and not req.category:
        return Proposal(req.kind, f"Which piece? {HELP}")
    if req.kind == "swap" and not req.product_id:
        return Proposal("swap", "Which product? Give its product id (p_XXXX).")
    if req.kind == "move" and not req.wall:
        return Proposal("move", "Which wall? North, south, east, west, the window wall or the door wall.")
    if not room.items and req.kind not in ("add", "swap"):
        return Proposal(req.kind, "Your room has no pieces yet: finish the design first.")
    d = room.model_dump(by_alias=True)
    catalog = load_catalog() if catalog is None else catalog
    if req.kind == "move":
        return _move(room, d, req)
    if req.kind == "remove":
        return _remove(room, d, req)
    if req.kind == "add":
        return _add(room, d, req.category, catalog)
    if req.kind in ("cheaper", "bigger", "smaller"):
        return _swap(room, d, req, catalog)
    if req.kind == "another":
        return _another(room, d, req, catalog)
    if req.kind == "cozy":
        return _cozy(room, d, catalog)
    if req.kind == "swap":
        return _swap_to(room, d, req, catalog)
    return _space(room, d)


# ------------------------------------------------------------------------- applying (after confirm)


class ApplyError(ValueError):
    """The accepted changes no longer match the room (e.g. the piece is gone)."""


def _target(items: list[dict], pid: str, owned: set[int], what: str) -> int:
    """The piece a remove / swap acts on: the last one with that product_id that is not the
    user's own, the same piece propose_* chose."""
    idx = [i for i, it in enumerate(items) if it["product_id"] == pid and i not in owned]
    if not idx:
        raise ApplyError(f"cannot {what} {pid}: it is not in the room, or it is the user's own")
    return idx[-1]


def apply_changes(room: Room, changes: list[ProposedChange], catalog: list[dict] | None = None) -> Room:
    """Accepted changes -> the new Room. Sizes and prices of added / swapped pieces come from the
    catalog, never from the change; the design rules are checked again on the result."""
    d = room.model_dump(by_alias=True)
    items = d["items"]
    owned = _owned(d)
    by_id = {p["product_id"]: p for p in (load_catalog() if catalog is None else catalog)}
    moved: dict[str, int] = {}  # product_id -> how many of its moves were applied

    def product(pid: str) -> dict:
        if pid not in by_id:
            raise ApplyError(f"{pid} is not in the catalog")
        return by_id[pid]

    for c in changes:
        pose = {k: getattr(c, k) for k in ("x_cm", "y_cm", "rotation_deg") if getattr(c, k) is not None}
        if c.op == "remove":
            i = _target(items, c.product_id, owned, "remove")
            del items[i]
            owned = {k - (k > i) for k in owned if k != i}
        elif c.op == "swap":
            i = _target(items, c.product_id, owned, "swap")
            items[i] = {**_item_from(product(c.new_product_id), "Swapped on your request"), **pose}
        elif c.op == "add":
            items.append({**_item_from(product(c.product_id), "Added on your request"), **pose})
        else:  # move / rotate: the n-th piece with this product_id gets the n-th move
            idx = [i for i, it in enumerate(items) if it["product_id"] == c.product_id]
            n = moved.get(c.product_id, 0)
            if n >= len(idx):
                raise ApplyError(f"cannot move {c.product_id}: it is not in the room")
            moved[c.product_id] = n + 1
            items[idx[n]].update(pose if c.op == "move" else {"rotation_deg": c.rotation_deg})
    placed = all(it.get("x_cm") is not None for it in items)
    checks = to_checks(check(d)) if placed and items else None
    return update_room(room, "solver", items=items, checks=checks)
