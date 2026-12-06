"""
solver_helpers.py

Owner: Person 4 (Space)
Purpose: Small room and item builders for the solver tests.
"""

import copy
import json
from pathlib import Path

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"
SOLVER_CATEGORIES = {"bed", "wardrobe", "nightstand", "sofa", "table", "rug", "lighting", "decor", "desk_chair",
                     "tv_unit", "bench", "desk"}


def sample_room() -> dict:
    """The team's sample room, unplaced, without checks, with only the categories the
    solver handles (the shared file still lists a category the solver no longer uses)."""
    r = json.loads(SAMPLE.read_text())
    r["items"] = [it for it in r["items"] if it["category"] in SOLVER_CATEGORIES]
    for it in r["items"]:
        it["x_cm"] = it["y_cm"] = it["rotation_deg"] = None
    r["checks"] = None
    return r


def item(cat, w, d, h, x=None, y=None, rot=None, pid=None, price=100, **extra):
    it = {"product_id": pid or f"t_{cat}", "category": cat, "x_cm": x, "y_cm": y, "rotation_deg": rot,
          "w_cm": w, "d_cm": d, "h_cm": h, "price_sar": price, "reason": "test"}
    it.update(extra)
    return it


def room(W, L, items, openings=(), rtype="bedroom", keep=()):
    return {
        "id": "t", "room": {"type": rtype, "width_cm": W, "length_cm": L, "height_cm": 280},
        "openings": [dict(o) for o in openings],
        "intake": {"users": "single", "keep_items": list(keep), "priorities": []},
        "items": copy.deepcopy(list(items)),
    }


def door(wall, off, width=90, **extra):
    d = {"kind": "door", "wall": wall, "offset_cm": off, "width_cm": width, "confidence": 1.0, "confirmed": True}
    d.update(extra)
    return d


def window(wall, off, width=120, **extra):
    d = {"kind": "window", "wall": wall, "offset_cm": off, "width_cm": width, "confidence": 1.0, "confirmed": True}
    d.update(extra)
    return d
