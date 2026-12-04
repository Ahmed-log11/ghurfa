"""What the Stylist (Product Selection) needs from the solver.

1. `size_limits(room)`: BEFORE any product is picked, the largest footprint that
   can stand in the room for each category. Only user-owned items that already
   have a position (intake.keep_items) are taken into account; everything else
   is assumed not chosen yet. Use it as the "fits the room" filter on the catalog.

2. `product_fits(limits, category, w, d)`: does one catalog product pass that filter.

3. `try_product(room, product, replace_index=None)`: AFTER products are picked,
   re-solve the room with one product added or swapped in, at its real catalog
   size, and say whether every hard rule still passes. Use it for cheaper swaps
   ("fits the same space") and for answering a "doesn't fit" request.

The limits are per item, for an otherwise empty room: a 200 cm bed and a 240 cm
wardrobe may each fit alone but not together. `try_product` (or solving the
full selection) is the real test. Nothing here changes a product's size.

Owner: Person 4 (Space)
"""
from __future__ import annotations

import copy
from typing import Optional

from .placement import WALL_CATS, Ctx, Geo, _fixed_poses, _space_options, fits_space, solve
from .rules import FLAT_CATS, Spec

CATEGORIES = ("bed", "wardrobe", "nightstand", "sofa", "table", "rug", "lighting", "decor", "desk_chair",
              "tv_unit", "bench", "desk")


def size_limits(room: dict, categories=CATEGORIES) -> dict:
    """{"room_id", "limits": {category: {"along_wall", "options": [[w, d], ...]}}, "note"}.

    options are the largest free rectangles, widest first: a product fits when its
    width <= w and depth <= d for at least one option. along_wall=True means the
    width runs along a wall (bed, wardrobe, sofa, ...), so width and depth may not
    be swapped. An empty options list means no product of that category fits.
    """
    ctx = Ctx(room)
    fixed = _fixed_poses(room, set())
    geo = Geo(ctx, [fixed.get(i) for i in range(len(ctx.items))], partial=True)
    limits = {}
    for cat in categories:
        spec = Spec(-1, cat, 0.0, 0.0, 0.0, cat in FLAT_CATS, None, "")
        is_wall = cat in WALL_CATS
        opts = _space_options(ctx, geo, spec, is_wall)
        if not is_wall:  # a free item may turn, so [w, d] and [d, w] are the same space
            opts = sorted({(max(o), min(o)) for o in opts}, key=lambda o: -o[0])
            opts = [o for o in opts if not any(p[0] >= o[0] and p[1] >= o[1] and p != o for p in opts)]
        limits[cat] = {"along_wall": is_wall, "options": [[w, d] for w, d in opts]}
    owned = [ctx.items[i].product_id for i in sorted(fixed)]
    note = ("largest size for one item of each category, room otherwise empty"
            + (f"; user-owned items kept in place: {', '.join(owned)}" if owned else ""))
    return {"room_id": room.get("id"), "limits": limits, "note": note}


def product_fits(limits: dict, category: str, width_cm: float, depth_cm: float) -> bool:
    """True when a product of this category and real size passes size_limits()."""
    lim = limits["limits"].get(category) if "limits" in limits else limits.get(category)
    if lim is None:
        raise ValueError(f"no size limit for category {category!r}")
    return fits_space(float(width_cm), float(depth_cm), lim["options"], lim["along_wall"])


def try_product(room: dict, product: dict, replace_index: Optional[int] = None, seed: int = 0) -> dict:
    """Re-solve the room with `product` added (replace_index=None) or swapped in for
    items[replace_index]. product needs product_id, category, w_cm, d_cm, h_cm,
    price_sar (catalog values; reason optional).

    Returns {"fits", "failed", "room"}: fits is True when every hard rule passes;
    room is the solved copy (positions filled), for the Stylist to read, not to keep.
    A user-owned item (intake.keep_items) is never replaced.
    """
    new = copy.deepcopy(room)
    it = {
        "product_id": product["product_id"], "category": product["category"],
        "x_cm": None, "y_cm": None, "rotation_deg": None,
        "w_cm": float(product["w_cm"]), "d_cm": float(product["d_cm"]), "h_cm": float(product["h_cm"]),
        "price_sar": float(product["price_sar"]), "reason": product.get("reason", "candidate"),
    }
    for k in ("screen_in", "seats"):
        if product.get(k) is not None:
            it[k] = product[k]
    if replace_index is None:
        new["items"].append(it)
    else:
        old = room["items"][replace_index]
        keep = (room.get("intake") or {}).get("keep_items") or []
        if replace_index in keep or old.get("product_id") in keep:
            raise ValueError(f"item {replace_index} is user-owned: replacing it needs the user's approval")
        if old["category"] != it["category"]:
            raise ValueError(f"item {replace_index} is a {old['category']}, not a {it['category']}")
        new["items"][replace_index] = it
    owned = _fixed_poses(new, set())
    for k, x in enumerate(new["items"]):  # only user-owned items keep their positions
        if k not in owned:
            x["x_cm"] = x["y_cm"] = x["rotation_deg"] = None
    res = solve(new, seed=seed, diagnose_failures=False)
    checks = res["room"]["checks"]
    return {"fits": checks["all_rules_pass"], "failed": checks["failed"], "room": res["room"]}
