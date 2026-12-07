"""
rules.py

Owner: Person 4 (Space)
Purpose: Design rules as pass/fail functions: walkway >= 60 cm, door swing clear, bed not under window, TV rules, front clearances, 5 cm margin (every number in design_rules.py).
Reads (Room state): room, openings, items
Writes (Room state): checks

Design rules. Each public rule is a pure function (room, layout) -> RuleOutcome.

`room` is a room dict (or a prepared `Ctx`); `layout` is a list, one entry per
item index, of (x_cm, y_cm, rotation_deg) or None when the item is not placed.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Optional

from . import geometry as G
from .geometry import EPS

FLAT_CATS = frozenset({"rug"})
FRONT_CATS = frozenset({"wardrobe", "nightstand", "sofa", "desk", "tv_unit", "bench"})
ANY_SIDE_CATS = frozenset({"table", "desk_chair"})
NO_SIDE_CATS = frozenset({"lighting", "decor", "rug"})
from .design_rules import (AGAINST_WALL_MAX_GAP_CM, BED_FOOT_MIN_CM, BED_SIDE_MIN_CM,  # noqa: E402
                           BED_SIDE_SKIP_HEAD_CM, BODY_CM, COFFEE_TABLE_GAP_CM, COFFEE_TABLE_REACH_CM,
                           DESK_MIN_W_CM, DOUBLE_BED_MIN_W_CM, FRONT_CLEARANCE_CM, GRID_CM,
                           BED_SIDE_ZONE_CM, HEADBOARD_MAX_GAP_CM, LIGHTING_WALL_MAX_GAP_CM, MARGIN_CM, NIGHTSTAND_MAX_GAP_CM, SEAT_MAX_OFF_AXIS_DEG,
                           SOFA_FRONT_INSET_CM, SURFACE_CATS, TABLETOP_CATS, TABLETOP_MAX_H_CM,
                           TALL_FURNITURE_MIN_H_CM, TALL_FURNITURE_MIN_W_CM, TV_DOOR_GAP_CM,
                           TV_MAX_DIAG_RATIO, TV_MAX_OFF_AXIS_DEG, TV_MIN_DIAG_RATIO, TV_WINDOW_GAP_CM,
                           WINDOW_SILL_CM, WINDOW_ZONE_DEPTH_CM)

Pose = tuple[float, float, float]


@dataclass
class RuleOutcome:
    id: str
    applies: bool
    passed: bool
    penalty: float
    detail: str = ""
    measured_cm: Optional[float] = None
    level: str = "hard"  # "hard" rules go into checks; "soft" ones are good practice only

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Spec:
    index: int
    cat: str
    w: float
    d: float
    h: float
    flat: bool
    screen_in: Optional[float]
    product_id: str


def role(spec: Spec) -> str:
    """Like the team solver: the catalogue's one `desk_chair` category is a desk when it is
    wide (80 cm and up) and a chair otherwise. The lab `desk` category is always a desk."""
    if spec.cat == "desk_chair":
        return "desk" if spec.w >= DESK_MIN_W_CM else "chair"
    return spec.cat


@dataclass(frozen=True)
class Op:
    index: int
    kind: str
    wall: str
    off: float
    width: float
    hinge: Optional[str]
    swing: str
    sill: Optional[float]


class Ctx:
    """Everything about a room that does not depend on the layout."""

    def __init__(self, room: dict):
        r = room["room"]
        self.W = float(r["width_cm"])
        self.L = float(r["length_cm"])
        self.rtype = r["type"]
        self.ops = tuple(
            Op(k, o["kind"], o["wall"], float(o["offset_cm"]), float(o["width_cm"]),
               o.get("hinge"), o.get("swing") or "in", o.get("sill_cm"))
            for k, o in enumerate(room.get("openings", []))
        )
        self.items = tuple(
            Spec(k, it["category"], float(it["w_cm"]), float(it["d_cm"]), float(it["h_cm"]),
                 it["category"] in FLAT_CATS, it.get("screen_in"), it.get("product_id", ""))
            for k, it in enumerate(room["items"])
        )
        self.doors = [o for o in self.ops if o.kind == "door"]
        self.windows = [o for o in self.ops if o.kind == "window"]
        self.door_zones = [
            z for z in (G.door_zone(o.wall, o.off, o.width, o.hinge, o.swing, self.W, self.L, o.index)
                        for o in self.doors) if z is not None
        ]
        self._fp: dict = {}

    def fp(self, i: int, rot: float) -> tuple[float, float]:
        key = (i, rot)
        v = self._fp.get(key)
        if v is None:
            s = self.items[i]
            v = G.footprint(s.w, s.d, rot)
            self._fp[key] = v
        return v

    def rect(self, i: int, pose: Pose) -> G.Rect:
        x, y, rot = pose
        fx, fy = self.fp(i, rot)
        return (x - fx / 2, y - fy / 2, x + fx / 2, y + fy / 2)


def as_ctx(room) -> Ctx:
    return room if isinstance(room, Ctx) else Ctx(room)


def layout_from_room(room: dict) -> list[Optional[Pose]]:
    out = []
    for it in room["items"]:
        if it.get("x_cm") is None or it.get("y_cm") is None:
            out.append(None)
        else:
            out.append((float(it["x_cm"]), float(it["y_cm"]), float(it.get("rotation_deg") or 0.0)))
    return out


def is_tabletop(spec: Spec) -> bool:
    """A table lamp or a small decor piece: it can stand on a nightstand, desk or table."""
    return spec.cat in TABLETOP_CATS and spec.h <= TABLETOP_MAX_H_CM[spec.cat]


def surfaces_in_use(ctx: Ctx, layout, rects=None) -> dict[int, int]:
    """{tabletop item: the surface it stands on}. A tabletop piece stands on a surface when its centre is
    over that surface and its footprint fits on it. Found from the positions only, so the Room needs no height."""
    rects = rects or [ctx.rect(i, p) if p is not None else None for i, p in enumerate(layout)]
    hosts = [j for j, s in enumerate(ctx.items) if s.cat in SURFACE_CATS and rects[j] is not None]
    out = {}
    for i, s in enumerate(ctx.items):
        if rects[i] is None or not is_tabletop(s):
            continue
        x, y = layout[i][0], layout[i][1]
        for j in hosts:
            r = rects[j]
            if r[0] - EPS <= x <= r[2] + EPS and r[1] - EPS <= y <= r[3] + EPS \
                    and min(s.w, s.d) <= min(r[2] - r[0], r[3] - r[1]) + EPS:
                out[i] = j
                break
    return out


class Geo:
    """Layout geometry computed once and shared by all rules.

    partial=True treats unplaced items as absent (used by the greedy placer),
    instead of failing them.
    """

    def __init__(self, ctx: Ctx, layout, partial: bool = False):
        self.ctx = ctx
        self.layout = list(layout)
        self.partial = partial
        self.rects = [ctx.rect(i, p) if p is not None else None for i, p in enumerate(self.layout)]
        # tabletop pieces standing on a surface (a lamp on a nightstand): off the floor, so no floor rule sees them
        self.on_top = surfaces_in_use(ctx, self.layout, self.rects)
        self.solid = [i for i, r in enumerate(self.rects)
                      if r is not None and not ctx.items[i].flat and i not in self.on_top]
        self._grids: dict = {}

    def grid(self, body: float = BODY_CM) -> G.WalkGrid:
        g = self._grids.get(body)
        if g is None:
            g = G.WalkGrid(self.ctx.W, self.ctx.L, [self.rects[i] for i in self.solid], body, GRID_CM)
            self._grids[body] = g
        return g


def _name(ctx: Ctx, i: int) -> str:
    return f"{ctx.items[i].cat}[{i}]"


def _out(rule_id, pen, details, measured=None, applies=True) -> RuleOutcome:
    passed = pen <= EPS
    return RuleOutcome(rule_id, applies, passed, 0.0 if passed else round(pen, 4),
                       "; ".join(details) if details else ("ok" if passed else ""), measured)


# ------------------------------------------------------------------------------------ rules


def _inside_room(g: Geo) -> RuleOutcome:
    """Every item is placed and stands inside the room (0.5 cm tolerance, as in the team solver)."""
    ctx, rects = g.ctx, g.rects
    pen, det = 0.0, []
    for i, r in enumerate(rects):
        if r is None:
            if not g.partial:
                pen += 10
                det.append(f"{_name(ctx, i)} not placed")
            continue
        out = max(0.0, -r[0]) + max(0.0, r[2] - ctx.W) + max(0.0, -r[1]) + max(0.0, r[3] - ctx.L)
        if out > 0.5:
            pen += 1 + out / 10
            det.append(f"{_name(ctx, i)} sticks {out:.0f} cm out of the room")
    return _out("inside_room", pen, det)


def _safety_margin(g: Geo) -> RuleOutcome:
    """5 cm between any two solid items (overlapping items fail it too). Walls are not
    included: items may stand flat against a wall, as in the team solver."""
    ctx, rects, sol = g.ctx, g.rects, g.solid
    pen, det, smallest = 0.0, [], math.inf
    for a in range(len(sol)):
        ra = rects[sol[a]]
        for b in range(a + 1, len(sol)):
            gap = G.rect_gap(ra, rects[sol[b]])
            smallest = min(smallest, gap)
            if gap < MARGIN_CM - EPS:
                pen += 1 + (MARGIN_CM - gap) / 10
                if gap < 0:
                    det.append(f"{_name(ctx, sol[a])} overlaps {_name(ctx, sol[b])}")
                else:
                    det.append(f"{_name(ctx, sol[a])} and {_name(ctx, sol[b])} are {gap:.1f} cm apart")
    return _out("safety_margin_5", pen, det, None if smallest == math.inf else round(smallest, 1))


def _door_swing(g: Geo) -> RuleOutcome:
    ctx = g.ctx
    if not ctx.doors:
        return RuleOutcome("door_swing_clear", False, True, 0.0, "no door")
    pen, det = 0.0, []
    for z in ctx.door_zones:
        for i in g.solid:
            p = z.penetration(g.rects[i])
            if p > EPS:
                pen += 1 + p / 10
                det.append(f"{_name(ctx, i)} is {p:.0f} cm into the swing of door {z.opening_index}")
    return _out("door_swing_clear", pen, det)


def use_sides(spec: Spec, rot: float) -> tuple[tuple[str, ...], str]:
    """Footprint sides a person must be able to reach, and whether 'all' or 'any' of them."""
    r = role(spec)
    if r in NO_SIDE_CATS:
        return (), "none"
    card = G.cardinal(rot)
    if r in ANY_SIDE_CATS or r == "chair" or card is None:
        return ("N", "E", "S", "W"), "any"
    if spec.cat == "bed":
        d_along_y = card in (0, 180)
        long_along_y = d_along_y if spec.d >= spec.w else not d_along_y
        sides = ("E", "W") if long_along_y else ("N", "S")
        return sides, ("all" if spec.w >= DOUBLE_BED_MIN_W_CM else "any")
    if r in FRONT_CATS:
        return (G.FRONT_SIDE[card],), "all"
    return (), "none"


def walk_reach(g: Geo, body: float = BODY_CM):
    """(door_ok, list of unreachable item indexes, grid, reached set)."""
    ctx = g.ctx
    half = body / 2
    grid = g.grid(body)
    seeds = [grid.box(*G.entry_box(o.wall, o.off, o.width, half, ctx.W, ctx.L)) for o in ctx.doors]
    reached = grid.reach(seeds) if not grid.empty else set()
    door_ok = bool(reached)
    bad = []
    for i, p in enumerate(g.layout):
        if p is None:
            continue
        sides, mode = use_sides(ctx.items[i], p[2])
        if not sides:
            continue
        r = g.rects[i]
        ok = [grid.box_reached(reached, grid.box(*G.side_box(r, s, half))) for s in sides]
        if not (all(ok) if mode == "all" else any(ok)):
            bad.append(i)
    return door_ok, bad, grid, reached


def narrowest_passage(g: Geo):
    """Narrowest gap (>= 60 cm) between two solids or a solid and a wall that the
    60 cm body actually walks through. Returns (gap_cm, (x0, y0), (x1, y1)) or None."""
    ctx = g.ctx
    if not ctx.doors:
        return None
    _, _, grid, reached = walk_reach(g)
    best = None
    rects = [g.rects[i] for i in g.solid]
    W, L = ctx.W, ctx.L
    walls = [(-1e9, -1e9, 0.0, 1e9), (W, -1e9, 1e9, 1e9), (-1e9, -1e9, 1e9, 0.0), (-1e9, L, 1e9, 1e9)]
    cand = []
    for a in range(len(rects)):
        for b in list(range(a + 1, len(rects))) + [-(k + 1) for k in range(4)]:
            ra = rects[a]
            rb = rects[b] if b >= 0 else walls[-b - 1]
            for axis in (0, 1):
                o = 1 - axis
                lo, hi = max(ra[o], rb[o]), min(ra[o + 2], rb[o + 2])
                if b < 0:
                    lo, hi = ra[o], ra[o + 2]
                if hi - lo <= EPS:
                    continue
                if ra[axis + 2] <= rb[axis]:
                    g0, g1 = ra[axis + 2], rb[axis]
                elif rb[axis + 2] <= ra[axis]:
                    g0, g1 = rb[axis + 2], ra[axis]
                else:
                    continue
                gap = g1 - g0
                if gap < BODY_CM - EPS or (best is not None and gap >= best[0]):
                    continue
                mid_a, mid_o = (g0 + g1) / 2, (lo + hi) / 2
                if axis == 0:
                    box = grid.box(mid_a - 2.5, mid_a + 2.5, lo, hi)
                    p0, p1 = (g0, mid_o), (g1, mid_o)
                else:
                    box = grid.box(lo, hi, mid_a - 2.5, mid_a + 2.5)
                    p0, p1 = (mid_o, g0), (mid_o, g1)
                if grid.box_reached(reached, box):
                    best = (gap, p0, p1)
    return best


def _walkway(g: Geo, measure: bool = False) -> RuleOutcome:
    ctx = g.ctx
    if not ctx.doors:
        return RuleOutcome("walkway_min_60", True, True, 0.0, "no door: nothing to walk from")
    door_ok, bad, _, _ = walk_reach(g)
    pen = len(bad) + (0 if door_ok else 1)
    det = []
    if not door_ok:
        det.append("the doorway is blocked")
    if bad:
        det.append("cannot reach the use side of " + ", ".join(_name(ctx, i) for i in bad))
    measured = None
    if measure:
        np_ = narrowest_passage(g)
        measured = round(np_[0], 1) if np_ else None
        if measured is not None and pen == 0:
            det.append(f"narrowest walkway {measured:.0f} cm")
    return _out("walkway_min_60", pen, det, measured)


# ----------------------------------------------- zone helpers (same zones as the team solver)


def local_zone(ctx: Ctx, i: int, pose: Pose, u0: float, u1: float, v0: float, v1: float):
    """Rectangle in item i's own frame: u runs across its width (centre = 0), v from its
    centre towards its front. None if the item is not square to the walls."""
    if G.cardinal(pose[2]) is None:
        return None
    x, y, rot = pose
    fx, fy = G.bearing_vec((rot + 180) % 360)   # front
    lx, ly = -fy, fx                            # across
    pts = [(x + u * lx + v * fx, y + u * ly + v * fy) for u in (u0, u1) for v in (v0, v1)]
    return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))


def front_zone(ctx: Ctx, i: int, pose: Pose, depth: float, inset: float = 0.0):
    """Floor strip in front of an item, as wide as the item minus `inset` at each end."""
    s = ctx.items[i]
    return local_zone(ctx, i, pose, -s.w / 2 + inset, s.w / 2 - inset, s.d / 2, s.d / 2 + depth)


def back_wall(pose: Pose) -> Optional[str]:
    card = G.cardinal(pose[2])
    return None if card is None else G.BACK_WALL[card]


def back_gap(g: Geo, i: int) -> float:
    wall = back_wall(g.layout[i])
    return math.inf if wall is None else G.rect_wall_dist(g.rects[i], wall, g.ctx.W, g.ctx.L)


def blocked(g: Geo, zone, ignore=()) -> tuple[float, list[int]]:
    """Area of `zone` outside the room or covered by solid items, and who covers it."""
    ctx = g.ctx
    total = (zone[2] - zone[0]) * (zone[3] - zone[1])
    inside = G.intersect(zone, (0.0, 0.0, ctx.W, ctx.L))
    amount = total - ((inside[2] - inside[0]) * (inside[3] - inside[1]) if inside else 0.0)
    who = []
    for j in g.solid:
        if j in ignore:
            continue
        a = G.overlap_area(zone, g.rects[j])
        if a > EPS:
            amount += a
            who.append(j)
    return amount, who


def _placed_roles(g: Geo, *roles: str) -> list[int]:
    """Placed items of these roles that stand on the floor (a lamp on a nightstand is not on the floor)."""
    return [i for i, s in enumerate(g.ctx.items)
            if role(s) in roles and g.layout[i] is not None and i not in g.on_top]


def _na(rule_id: str, why: str) -> RuleOutcome:
    return RuleOutcome(rule_id, False, True, 0.0, why)


def _area_pen(a: float) -> float:
    return 1 + math.sqrt(max(a, 0.0)) / 10


# ------------------------------------------------------------ windows and tall furniture


def _window_not_blocked(g: Geo) -> RuleOutcome:
    """Nothing taller than the sill (default 100 cm) stands within 40 cm of a window. Lamps are allowed."""
    ctx = g.ctx
    if not ctx.windows:
        return _na("window_not_blocked", "no window")
    pen, det = 0.0, []
    for o in ctx.windows:
        zone = G.opening_square(o.wall, o.off, o.width, WINDOW_ZONE_DEPTH_CM, ctx.W, ctx.L)
        sill = o.sill if o.sill is not None else WINDOW_SILL_CM
        for i in g.solid:
            s = ctx.items[i]
            if role(s) == "lighting" or s.h <= sill:
                continue
            a = G.overlap_area(zone, g.rects[i])
            if a > EPS:
                pen += _area_pen(a)
                det.append(f"{_name(ctx, i)} ({s.h:.0f} cm tall) stands in front of the {o.wall} window")
    return _out("window_not_blocked", pen, det)


def _tall_against_wall(g: Geo) -> RuleOutcome:
    """Wardrobes and decor 150 cm and taller stand with their back within 10 cm of a wall."""
    ctx = g.ctx
    tall = [i for i in _placed_roles(g, "wardrobe", "decor")
            if ctx.items[i].h >= TALL_FURNITURE_MIN_H_CM and ctx.items[i].w >= TALL_FURNITURE_MIN_W_CM]
    if not tall:
        return _na("tall_furniture_against_wall", "no tall furniture")
    pen, det = 0.0, []
    for i in tall:
        gap = back_gap(g, i)
        if gap > AGAINST_WALL_MAX_GAP_CM + EPS:
            pen += 1 + min(gap, 1000) / 10
            det.append(f"tall {_name(ctx, i)} is {min(gap, 1000):.0f} cm from the wall behind it")
    return _out("tall_furniture_against_wall", pen, det)


# ------------------------------------------------------------------------------- bed


def _beds(g: Geo) -> list[int]:
    return _placed_roles(g, "bed")


def _bed_headboard(g: Geo) -> RuleOutcome:
    """Headboard within 10 cm of a solid wall, and not across a door."""
    ctx = g.ctx
    beds = _beds(g)
    if not beds:
        return _na("bed_headboard_against_wall", "no bed")
    pen, det, measured = 0.0, [], None
    for i in beds:
        wall = back_wall(g.layout[i])
        if wall is None:
            pen += 5
            det.append(f"{_name(ctx, i)} is not square to a wall")
            continue
        gap = back_gap(g, i)
        measured = round(gap, 1)
        if gap > HEADBOARD_MAX_GAP_CM + EPS:
            pen += 1 + (gap - HEADBOARD_MAX_GAP_CM) / 10
            det.append(f"headboard is {gap:.0f} cm from the {wall} wall")
        a0, a1 = G.rect_wall_extent(g.rects[i], wall)
        for o in ctx.doors:
            ov = G.span_overlap(a0, a1, o.off, o.off + o.width) if o.wall == wall else 0.0
            if ov > EPS:
                pen += 1 + ov / 10
                det.append(f"the headboard crosses a door ({ov:.0f} cm)")
    return _out("bed_headboard_against_wall", pen, det, measured)


def _bed_window(g: Geo) -> RuleOutcome:
    """The headboard is not under a window (window on the headboard wall, bed within 40 cm of it)."""
    ctx = g.ctx
    beds = _beds(g)
    if not beds or not ctx.windows:
        return _na("bed_not_under_window", "no bed or no window")
    pen, det = 0.0, []
    for i in beds:
        wall = back_wall(g.layout[i])
        if wall is None or back_gap(g, i) > WINDOW_ZONE_DEPTH_CM:
            continue
        a0, a1 = G.rect_wall_extent(g.rects[i], wall)
        for o in ctx.windows:
            ov = G.span_overlap(a0, a1, o.off, o.off + o.width) if o.wall == wall else 0.0
            if ov > EPS:
                pen += 1 + ov / 10
                det.append(f"a window is behind the headboard ({ov:.0f} cm)")
    return _out("bed_not_under_window", pen, det)


def _bed_side_access(g: Geo) -> RuleOutcome:
    """60 cm free beside the bed, from 50 cm after the headboard to the foot: both sides from
    120 cm wide, one side for a single bed."""
    ctx = g.ctx
    beds = _beds(g)
    if not beds:
        return _na("bed_side_access_60", "no bed")
    pen, det = 0.0, []
    for i in beds:
        s, p = ctx.items[i], g.layout[i]
        v0, v1 = -s.d / 2 + BED_SIDE_SKIP_HEAD_CM, s.d / 2
        left = local_zone(ctx, i, p, -s.w / 2 - BED_SIDE_MIN_CM, -s.w / 2, v0, v1)
        right = local_zone(ctx, i, p, s.w / 2, s.w / 2 + BED_SIDE_MIN_CM, v0, v1)
        if left is None:
            continue
        al, wl = blocked(g, left, {i})
        ar, wr = blocked(g, right, {i})
        if s.w >= DOUBLE_BED_MIN_W_CM:
            a = (al if al > EPS else 0) + (ar if ar > EPS else 0)
            if a > EPS:
                pen += _area_pen(a)
                det.append(f"{_name(ctx, i)} needs {BED_SIDE_MIN_CM:.0f} cm free on both sides")
        elif al > EPS and ar > EPS:
            pen += _area_pen(min(al, ar))
            det.append(f"{_name(ctx, i)} needs {BED_SIDE_MIN_CM:.0f} cm free on one side")
    return _out("bed_side_access_60", pen, det)


def _bed_foot(g: Geo) -> RuleOutcome:
    ctx = g.ctx
    beds = _beds(g)
    if not beds:
        return _na("bed_foot_clearance_60", "no bed")
    pen, det = 0.0, []
    for i in beds:
        z = front_zone(ctx, i, g.layout[i], BED_FOOT_MIN_CM)
        if z is None:
            continue
        a, who = blocked(g, z, {i})
        if a > EPS:
            pen += _area_pen(a)
            det.append(f"less than {BED_FOOT_MIN_CM:.0f} cm free at the foot of {_name(ctx, i)}"
                       + (f" ({', '.join(_name(ctx, j) for j in who)})" if who else ""))
    return _out("bed_foot_clearance_60", pen, det)


def _nightstand(g: Geo) -> RuleOutcome:
    """A nightstand stands within 10 cm of a bed head, on the headboard wall, against it."""
    ctx = g.ctx
    stands, beds = _placed_roles(g, "nightstand"), _beds(g)
    if not stands or not beds:
        return _na("nightstand_beside_bed", "no nightstand or no bed")
    pen, det = 0.0, []
    for i in stands:
        best = min(max(0.0, G.rect_gap(g.rects[i], g.rects[k]))
                   + (0.0 if back_wall(g.layout[i]) == back_wall(g.layout[k]) else 50.0)
                   + max(0.0, min(back_gap(g, i), 1000) - AGAINST_WALL_MAX_GAP_CM)
                   for k in beds)
        if best > NIGHTSTAND_MAX_GAP_CM + EPS:
            pen += 1 + (best - NIGHTSTAND_MAX_GAP_CM) / 10
            det.append(f"{_name(ctx, i)} is not right beside the bed head ({best:.0f}, max {NIGHTSTAND_MAX_GAP_CM:.0f})")
    return _out("nightstand_beside_bed", pen, det)


def _only_nightstands(g: Geo) -> RuleOutcome:
    """Nothing but nightstands stands beside a bed: a 50 cm strip along each long side,
    from the headboard to the foot (rugs are flat and do not count)."""
    ctx = g.ctx
    beds = _beds(g)
    if not beds:
        return _na("only_nightstands_beside_bed", "no bed")
    stands = set(_placed_roles(g, "nightstand"))
    pen, det = 0.0, []
    for i in beds:
        s, p = ctx.items[i], g.layout[i]
        for u0, u1 in ((-s.w / 2 - BED_SIDE_ZONE_CM, -s.w / 2), (s.w / 2, s.w / 2 + BED_SIDE_ZONE_CM)):
            z = local_zone(ctx, i, p, u0, u1, -s.d / 2, s.d / 2)
            if z is None:
                continue
            for j in g.solid:
                if j == i or j in stands:
                    continue
                a = G.overlap_area(z, g.rects[j])
                if a > EPS:
                    pen += _area_pen(a)
                    det.append(f"{_name(ctx, j)} stands beside {_name(ctx, i)}: only nightstands may")
    return _out("only_nightstands_beside_bed", pen, det)


def _lighting_against_wall(g: Geo) -> RuleOutcome:
    """A floor lamp stands against a wall (within 15 cm), never out in the middle of the room."""
    ctx = g.ctx
    lamps = _placed_roles(g, "lighting")
    if not lamps:
        return _na("lighting_against_wall", "no lighting")
    pen, det = 0.0, []
    for i in lamps:
        r = g.rects[i]
        gap = min(r[0], r[1], ctx.W - r[2], ctx.L - r[3])
        if gap > LIGHTING_WALL_MAX_GAP_CM + EPS:
            pen += 1 + (gap - LIGHTING_WALL_MAX_GAP_CM) / 10
            det.append(f"{_name(ctx, i)} is {gap:.0f} cm from the nearest wall (max {LIGHTING_WALL_MAX_GAP_CM:.0f})")
    return _out("lighting_against_wall", pen, det)


# -------------------------------------------------------------- storage, seating, desk


def _front_rule(g: Geo, rule_id: str, roles: tuple[str, ...], depth: float, inset: float = 0.0,
                ignore_roles: tuple[str, ...] = ()) -> RuleOutcome:
    ctx = g.ctx
    idx = _placed_roles(g, *roles)
    if not idx:
        return _na(rule_id, f"no {'/'.join(roles)}")
    skip = set(_placed_roles(g, *ignore_roles)) if ignore_roles else set()
    pen, det = 0.0, []
    for i in idx:
        z = front_zone(ctx, i, g.layout[i], depth, inset)
        if z is None:
            continue
        a, who = blocked(g, z, {i} | skip)
        if a > EPS:
            pen += _area_pen(a)
            det.append(f"{_name(ctx, i)} needs {depth:.0f} cm free in front"
                       + (f" ({', '.join(_name(ctx, j) for j in who)} in the way)" if who else " (wall too close)"))
    return _out(rule_id, pen, det)


def _wardrobe_front(g: Geo) -> RuleOutcome:
    return _front_rule(g, "wardrobe_front_clearance_90", ("wardrobe",), FRONT_CLEARANCE_CM["wardrobe"])


def _sofa_front(g: Geo) -> RuleOutcome:
    # bench is a lab extra and gets the same legroom as a sofa
    return _front_rule(g, "sofa_front_clearance_35", ("sofa", "bench"), FRONT_CLEARANCE_CM["sofa"],
                       inset=SOFA_FRONT_INSET_CM)


def _desk_front(g: Geo) -> RuleOutcome:
    # chairs move, so they may stand in the desk's 75 cm
    return _front_rule(g, "desk_clearance_75", ("desk",), FRONT_CLEARANCE_CM["desk"], ignore_roles=("chair",))


def _chair_at_desk(g: Geo) -> RuleOutcome:
    """When there is a desk, every desk chair stands at a desk: its centre in the 75 cm in
    front of it, facing it (within 45 degrees)."""
    ctx = g.ctx
    desks, chairs = _placed_roles(g, "desk"), _placed_roles(g, "chair")
    if not desks or not chairs:
        return _na("chair_at_desk", "no desk or no chair")
    pen, det = 0.0, []
    for c in chairs:
        best = math.inf
        for d in desks:
            z = front_zone(ctx, d, g.layout[d], FRONT_CLEARANCE_CM["desk"])
            if z is not None:   # distance from the chair's centre to that space (0 = inside)
                cx, cy = g.layout[c][0], g.layout[c][1]
                best = min(best, math.hypot(max(z[0] - cx, 0.0, cx - z[2]), max(z[1] - cy, 0.0, cy - z[3])))
        if best > EPS:
            pen += 1 + best / 10
            det.append(f"{_name(ctx, c)} is {best:.0f} cm from the space in front of the desk")
            continue
        # ...and faces the desk (its front points at the nearest desk, within 45 degrees)
        x, y, rot = g.layout[c]
        d = min(desks, key=lambda k: math.hypot(g.layout[k][0] - x, g.layout[k][1] - y))
        off = _angle(g.layout[d][0] - x, g.layout[d][1] - y, G.bearing_vec((180 + rot) % 360))
        if off > 45.0 + EPS:
            pen += 1 + (off - 45.0) / 10
            det.append(f"{_name(ctx, c)} is turned {off:.0f} deg away from the desk (max 45)")
    return _out("chair_at_desk", pen, det)


def coffee_tables(g: Geo) -> dict[int, tuple[int, float]]:
    """table -> (sofa, gap) for every table standing within 120 cm in front of a sofa."""
    out = {}
    for t in _placed_roles(g, "table"):
        best = None
        for s in _placed_roles(g, "sofa"):
            reach = front_zone(g.ctx, s, g.layout[s], COFFEE_TABLE_REACH_CM)
            if reach is not None and G.overlap_area(g.rects[t], reach) > EPS:
                gap = G.rect_gap(g.rects[t], g.rects[s])
                if best is None or gap < best[1]:
                    best = (s, gap)
        if best is not None:
            out[t] = best
    return out


def _coffee_table(g: Geo) -> RuleOutcome:
    pairs = coffee_tables(g)
    if not pairs:
        return _na("coffee_table_distance_35_50", "no table in front of a sofa")
    lo, hi = COFFEE_TABLE_GAP_CM
    pen, det, measured = 0.0, [], None
    for t, (s, gap) in pairs.items():
        measured = round(gap, 1)
        off = (lo - gap) if gap < lo - EPS else (gap - hi) if gap > hi + EPS else 0.0
        if off > 0:
            pen += 1 + off / 10
            det.append(f"{_name(g.ctx, t)} is {gap:.0f} cm from {_name(g.ctx, s)} (want {lo:.0f}-{hi:.0f})")
    return _out("coffee_table_distance_35_50", pen, det, measured)


def _seats(g: Geo):
    ctx = g.ctx
    seats = [i for i, s in enumerate(ctx.items) if s.cat == "sofa" and g.layout[i] is not None]
    if not seats:
        seats = [i for i, s in enumerate(ctx.items) if s.cat == "bed" and g.layout[i] is not None]
    return seats


def _angle(vx, vy, f) -> float:
    d = math.hypot(vx, vy)
    if d < EPS:
        return 180.0
    return math.degrees(math.acos(max(-1.0, min(1.0, (vx * f[0] + vy * f[1]) / d))))


def tv_seat_geometry(g: Geo, t: int):
    """For a placed TV, the seat that suits it best: (seat, dist, tv_angle, seat_angle, lo, hi,
    facing_pen, distance_pen). None if there is no seat."""
    ctx, p = g.ctx, g.layout[t]
    diag = (ctx.items[t].screen_in or 55.0) * 2.54
    lo, hi = TV_MIN_DIAG_RATIO * diag, TV_MAX_DIAG_RATIO * diag
    fvec = G.bearing_vec((180 + p[2]) % 360)
    sx, sy = p[0] + fvec[0] * ctx.items[t].d / 2, p[1] + fvec[1] * ctx.items[t].d / 2
    best = None
    for s in _seats(g):
        q = g.layout[s]
        vx, vy = q[0] - sx, q[1] - sy
        dist = math.hypot(vx, vy)
        a_tv = _angle(vx, vy, fvec)
        a_seat = _angle(-vx, -vy, G.bearing_vec((180 + q[2]) % 360))
        fp_ = (1 + (a_tv - TV_MAX_OFF_AXIS_DEG) / 10 if a_tv > TV_MAX_OFF_AXIS_DEG + EPS else 0.0) + \
              (1 + (a_seat - SEAT_MAX_OFF_AXIS_DEG) / 10 if a_seat > SEAT_MAX_OFF_AXIS_DEG + EPS else 0.0)
        dp = (1 + (lo - dist) / 10 if dist < lo - EPS else 0.0) + (1 + (dist - hi) / 10 if dist > hi + EPS else 0.0)
        if best is None or fp_ + dp < best[6] + best[7]:
            best = (s, dist, a_tv, a_seat, lo, hi, fp_, dp)
    return best


def _tv_common(g: Geo, rule_id: str, which: int) -> RuleOutcome:
    ctx = g.ctx
    tvs = [i for i, s in enumerate(ctx.items) if s.cat == "tv_unit"]
    if not tvs:
        return RuleOutcome(rule_id, False, True, 0.0, "no tv_unit")
    pen, det, measured = 0.0, [], None
    for t in tvs:
        if g.layout[t] is None:
            if not g.partial:
                pen += 5
                det.append(f"{_name(ctx, t)} not placed")
            continue
        b = tv_seat_geometry(g, t)
        if b is None:
            if not g.partial:
                pen += 1
                det.append("no sofa or bed to watch from")
            continue
        s, dist, a_tv, a_seat, lo, hi, fp_, dp = b
        if which == 0:
            pen += fp_
            measured = round(a_tv, 1)
            if fp_ > EPS:
                det.append(f"tv points {a_tv:.0f} deg off {_name(ctx, s)} (max {TV_MAX_OFF_AXIS_DEG:.0f}), "
                           f"seat turned {a_seat:.0f} deg away (max {SEAT_MAX_OFF_AXIS_DEG:.0f})")
        else:
            pen += dp
            measured = round(dist, 1)
            if dp > EPS:
                det.append(f"tv to {_name(ctx, s)}: {dist:.0f} cm (want {lo:.0f}-{hi:.0f} cm)")
    return _out(rule_id, pen, det, measured)


def _tv_faces(g: Geo) -> RuleOutcome:
    return _tv_common(g, "tv_faces_seating", 0)


def _tv(g: Geo) -> RuleOutcome:
    return _tv_common(g, "tv_viewing_distance", 1)


def _tv_openings(g: Geo) -> RuleOutcome:
    ctx = g.ctx
    tvs = [i for i, s in enumerate(ctx.items) if s.cat == "tv_unit" and g.layout[i] is not None]
    if not any(s.cat == "tv_unit" for s in ctx.items):
        return RuleOutcome("tv_away_from_openings", False, True, 0.0, "no tv_unit")
    pen, det = 0.0, []
    for t in tvs:
        card = G.cardinal(g.layout[t][2])
        if card is None:
            continue
        wall = G.BACK_WALL[card]
        r = g.rects[t]
        if G.rect_wall_dist(r, wall, ctx.W, ctx.L) > 15:
            continue
        a0, a1 = G.rect_wall_extent(r, wall)
        for o in ctx.ops:
            if o.wall != wall or o.kind == "ac":
                continue
            gap_needed = TV_WINDOW_GAP_CM if o.kind == "window" else TV_DOOR_GAP_CM
            ov = G.span_overlap(a0 - gap_needed, a1 + gap_needed, o.off, o.off + o.width)
            if ov > EPS:
                pen += 1 + ov / 10
                det.append(f"{_name(ctx, t)} is within {gap_needed:.0f} cm of a {o.kind} on the {wall} wall")
    return _out("tv_away_from_openings", pen, det)


# ---------------------------------------------------------------------------- public API

# The team plan's 15 rules, ids and order, then three of the user's (only nightstands beside the
# bed, lighting against a wall, the chair at the desk), then the TV rules.
FAST_RULES = (_inside_room, _safety_margin, _door_swing, _walkway, _window_not_blocked, _tall_against_wall,
              _bed_headboard, _bed_window, _bed_side_access, _bed_foot, _nightstand,
              _wardrobe_front, _sofa_front, _coffee_table, _desk_front,
              _only_nightstands, _lighting_against_wall, _chair_at_desk,
              _tv_faces, _tv, _tv_openings)
HARD_RULE_IDS = ("inside_room", "safety_margin_5", "door_swing_clear", "walkway_min_60",
                 "window_not_blocked", "tall_furniture_against_wall",
                 "bed_headboard_against_wall", "bed_not_under_window", "bed_side_access_60",
                 "bed_foot_clearance_60", "nightstand_beside_bed",
                 "wardrobe_front_clearance_90", "sofa_front_clearance_35",
                 "coffee_table_distance_35_50", "desk_clearance_75",
                 "only_nightstands_beside_bed", "lighting_against_wall", "chair_at_desk",
                 "tv_faces_seating", "tv_viewing_distance", "tv_away_from_openings")


def _public(fn, rule_id):
    def rule(room, layout) -> RuleOutcome:
        return fn(Geo(as_ctx(room), layout))
    rule.__name__ = rule_id
    rule.rule_id = rule_id
    return rule


_IMPL = dict(zip(HARD_RULE_IDS, FAST_RULES))
_IMPL["walkway_min_60"] = lambda g: _walkway(g, measure=True)
RULES = tuple(_public(_IMPL[k], k) for k in HARD_RULE_IDS)
(inside_room, safety_margin_5, door_swing_clear, walkway_min_60, window_not_blocked, tall_furniture_against_wall,
 bed_headboard_against_wall, bed_not_under_window, bed_side_access_60, bed_foot_clearance_60, nightstand_beside_bed,
 wardrobe_front_clearance_90, sofa_front_clearance_35, coffee_table_distance_35_50, desk_clearance_75,
 only_nightstands_beside_bed, lighting_against_wall, chair_at_desk,
 tv_faces_seating, tv_viewing_distance, tv_away_from_openings) = RULES


def _soft_fns():
    from .guidelines import SOFT_RULES
    return SOFT_RULES


def evaluate(ctx: Ctx, layout, measure: bool = False, partial: bool = False, soft: bool = True) -> list[RuleOutcome]:
    """Every hard rule, then (by default) every soft rule."""
    g = Geo(ctx, layout, partial)
    out = [_walkway(g, measure) if fn is _walkway else fn(g) for fn in FAST_RULES]
    if soft:
        out += [fn(g) for fn in _soft_fns()]
    return out


def hard_penalty(g: Geo) -> float:
    return sum(fn(g).penalty for fn in FAST_RULES)


def check(room: dict, layout=None) -> list[RuleOutcome]:
    """Score any layout (default: the positions stored in the room) with every rule.
    Returns all outcomes; only hard ones with applies=True belong in `checks`."""
    ctx = Ctx(room)
    return evaluate(ctx, layout_from_room(room) if layout is None else layout, measure=True)


def to_checks(outcomes) -> dict:
    """Exact contract shape for room['checks']: hard rules only."""
    applied = [o for o in outcomes if o.applies and o.level == "hard"]
    failed = [o.id for o in applied if not o.passed]
    return {"all_rules_pass": not failed, "failed": failed,
            "rules": [{"id": o.id, "pass": o.passed} for o in applied]}


def all_pass(outcomes) -> bool:
    return all(o.passed for o in outcomes if o.applies and o.level == "hard")

