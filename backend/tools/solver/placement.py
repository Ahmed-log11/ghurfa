"""
placement.py

Owner: Person 4 (Space)
Purpose: Placement search: scores candidate layouts by the rules and keeps the best; returns 'does not fit' requests.
Reads (Room state): room, openings, items
Writes (Room state): items (positions), checks

Layout search: simulated annealing with restarts, plus diagnosis when nothing passes.

The solver only ever writes x_cm, y_cm, rotation_deg and checks. Item sizes are
real catalogue products and are never changed, not even temporarily. When no
layout passes, the solver finds the item that does not fit (by dropping items
one at a time and re-solving) and describes the free space left for it, as a
`FitRequest`. Finding a real replacement product is the Product Selection
Agent's job (product_agent.py), not the solver's.
"""
from __future__ import annotations

import copy
import math
import random
import time
from dataclasses import asdict, dataclass, field
from typing import Optional

from . import geometry as G
from .geometry import EPS, WALLS
from .design_rules import (BED_CENTRE_TOLERANCE_CM, BED_FOOT_MIN_CM, DOUBLE_BED_MIN_W_CM, FRONT_CLEARANCE_CM,
                           NIGHTSTAND_MAX_GAP_CM, SURFACE_CATS)
from .rules import (BODY_CM, MARGIN_CM, Ctx, Geo, all_pass, back_wall, evaluate, hard_penalty, is_tabletop,
                    surfaces_in_use,
                    to_checks)

WALL_CATS = frozenset({"bed", "wardrobe", "nightstand", "sofa", "desk", "tv_unit"})
DROP_ORDER = ("decor", "lighting", "table", "desk_chair", "bench", "tv_unit", "desk",
              "nightstand", "rug", "sofa", "wardrobe", "bed")
HARD_WEIGHT = 1000.0
# The smallest real piece of each kind (w x d, cm): a single bed is 90 x 190, and so on.
# A fit request never asks for less: below this, no product of that kind exists anywhere.
MIN_SIZE_CM = {"bed": (90.0, 190.0), "wardrobe": (50.0, 45.0), "sofa": (120.0, 70.0), "desk": (60.0, 40.0),
               "tv_unit": (80.0, 30.0), "nightstand": (30.0, 30.0), "table": (40.0, 40.0)}
SNAP = 0.5  # positions are kept on a 0.5 cm grid so they round-trip through JSON exactly


@dataclass
class FitRequest:
    """An item that cannot be placed, and the free space the solver found for it.

    max_w_cm / max_d_cm describe free floor, not a product: the Product Selection
    Agent looks for a real catalogue product within them, and every candidate is
    re-solved with its real size before it is proposed.
    """
    item_index: int
    category: str
    max_w_cm: Optional[float]
    max_d_cm: Optional[float]
    message: str
    product_id: str = ""
    current_w_cm: float = 0.0
    current_d_cm: float = 0.0
    failed_rules: list = field(default_factory=list)
    space_options: list = field(default_factory=list)  # [(w, d), ...] free now, other items where they are
    room_space_options: list = field(default_factory=list)  # [(w, d), ...] free with only locked items placed
    along_wall: bool = True  # wall item: w must run along the wall; free item: any orientation

    def as_dict(self) -> dict:
        return asdict(self)


# ------------------------------------------------------------------------------ encoding


def _snap_in(v: float, lo: float, hi: float) -> float:
    lo_s, hi_s = math.ceil(lo / SNAP - EPS) * SNAP, math.floor(hi / SNAP + EPS) * SNAP
    if lo_s > hi_s:
        return round(((lo + hi) / 2) / SNAP) * SNAP
    return min(max(round(v / SNAP) * SNAP, lo_s), hi_s)


def free_rotations(ctx: Ctx, i: int) -> tuple[float, ...]:
    s = ctx.items[i]
    if s.cat in ("bench", "desk_chair"):
        return (0.0, 90.0, 180.0, 270.0)
    if abs(s.w - s.d) < EPS:
        return (0.0,)
    return (0.0, 90.0)


class Encoder:
    """Wall items: ('W', wall, t) with t the centre along the wall. Free items: ('F', x, y, rot)."""

    def __init__(self, ctx: Ctx):
        self.ctx = ctx
        n = len(ctx.items)
        self.is_wall = [ctx.items[i].cat in WALL_CATS for i in range(n)]
        self.walls_ok = []
        for i in range(n):
            ok = [w for w in WALLS if self.t_range(i, w)[0] <= self.t_range(i, w)[1] + EPS]
            self.walls_ok.append(ok or [max(WALLS, key=lambda w: G.wall_length(w, ctx.W, ctx.L))])
        self.rots = [free_rotations(ctx, i) for i in range(n)]

    def t_range(self, i, wall):
        s = self.ctx.items[i]
        length = G.wall_length(wall, self.ctx.W, self.ctx.L)
        return MARGIN_CM + s.w / 2, length - MARGIN_CM - s.w / 2

    def xy_range(self, i, rot):
        ctx = self.ctx
        fx, fy = ctx.fp(i, rot)
        m = 0.0 if ctx.items[i].flat else MARGIN_CM
        return (m + fx / 2, ctx.W - m - fx / 2), (m + fy / 2, ctx.L - m - fy / 2)

    def wall_gene(self, i, wall, t):
        lo, hi = self.t_range(i, wall)
        return ("W", wall, _snap_in(t, lo, hi))

    def free_gene(self, i, x, y, rot):
        (xl, xh), (yl, yh) = self.xy_range(i, rot)
        return ("F", _snap_in(x, xl, xh), _snap_in(y, yl, yh), rot)

    def decode(self, i, gene):
        ctx = self.ctx
        if gene[0] == "F":
            return (gene[1], gene[2], gene[3])
        _, wall, t = gene
        rot = G.WALL_ROT[wall]
        fx, fy = ctx.fp(i, rot)
        if wall == "north":
            return (t, MARGIN_CM + fy / 2, rot)
        if wall == "south":
            return (t, ctx.L - MARGIN_CM - fy / 2, rot)
        if wall == "west":
            return (MARGIN_CM + fx / 2, t, rot)
        return (ctx.W - MARGIN_CM - fx / 2, t, rot)

    def random_gene(self, i, rng):
        if self.is_wall[i]:
            wall = rng.choice(self.walls_ok[i])
            lo, hi = self.t_range(i, wall)
            return self.wall_gene(i, wall, rng.uniform(lo, max(lo, hi)))
        rot = rng.choice(self.rots[i])
        (xl, xh), (yl, yh) = self.xy_range(i, rot)
        return self.free_gene(i, rng.uniform(xl, max(xl, xh)), rng.uniform(yl, max(yl, yh)), rot)


# ---------------------------------------------------------------------------- soft cost


def soft_cost(g: Geo) -> float:
    """Weighted soft rules (guidelines.py); weights live in design_rules.SOFT_WEIGHTS."""
    from .guidelines import soft_penalty
    return soft_penalty(g)


# ------------------------------------------------------------------------------ annealing


class Annealer:
    def __init__(self, ctx: Ctx, fixed: dict, rng: random.Random):
        self.ctx, self.fixed, self.rng = ctx, fixed, rng
        self.enc = Encoder(ctx)
        n = len(ctx.items)
        self.movable = [i for i in range(n) if i not in fixed]
        self.wall_items = [i for i in self.movable if self.enc.is_wall[i]]
        self.free_items = [i for i in self.movable if not self.enc.is_wall[i]]
        cats = {i: ctx.items[i].cat for i in range(n)}
        self.beds = [i for i in range(n) if cats[i] == "bed"]
        self.sofas = [i for i in range(n) if cats[i] == "sofa"]
        self.tables = [i for i in range(n) if cats[i] == "table"]
        self._seen: dict = {}

    def cost(self, poses):
        key = tuple(poses)  # positions are on a 0.5 cm grid, so layouts repeat often
        hit = self._seen.get(key)
        if hit is None:
            g = Geo(self.ctx, poses)
            h = hard_penalty(g)
            hit = self._seen[key] = (HARD_WEIGHT * h + soft_cost(g), h)
            if len(self._seen) > 50000:
                self._seen.clear()
        return hit

    def _attach(self, i, genes, poses):
        """Targeted move: nightstand beside the bed head, rug/table onto its anchor."""
        ctx, enc, rng = self.ctx, self.enc, self.rng
        cat = ctx.items[i].cat
        if cat == "nightstand" and self.beds and G.cardinal(poses[self.beds[0]][2]) is not None:
            b = self.beds[0]
            bx, by, brot = poses[b]
            wall = G.BACK_WALL[G.cardinal(brot)]
            t = bx if wall in ("north", "south") else by
            off = ctx.items[b].w / 2 + MARGIN_CM + ctx.items[i].w / 2
            return enc.wall_gene(i, wall, t + rng.choice((-off, off)))
        if enc.is_wall[i]:
            return None
        anchor = None
        if cat == "rug" and self.beds:
            anchor = poses[self.beds[0]]
        elif cat in ("rug", "table") and self.sofas:
            xs = [poses[k] for k in self.sofas]
            anchor = (sum(p[0] for p in xs) / len(xs), sum(p[1] for p in xs) / len(xs))
            if len(xs) == 1:
                f = G.bearing_vec((180 + xs[0][2]) % 360)
                anchor = (anchor[0] + f[0] * 130, anchor[1] + f[1] * 130)
        if anchor is None:
            return None
        rot = rng.choice(enc.rots[i])
        return enc.free_gene(i, anchor[0] + rng.gauss(0, 5), anchor[1] + rng.gauss(0, 5), rot)

    def propose(self, genes, poses):
        rng, enc = self.rng, self.enc
        i = rng.choice(self.movable)
        g = genes[i]
        r = rng.random()
        if r < 0.12:
            ng = self._attach(i, genes, poses)
            if ng is not None:
                return [(i, ng)]
        if g[0] == "W":
            _, wall, t = g
            if r < 0.55:
                return [(i, enc.wall_gene(i, wall, t + rng.gauss(0, rng.choice((5.0, 20.0, 60.0)))))]
            if r < 0.85 or len(self.wall_items) < 2:
                w2 = rng.choice(enc.walls_ok[i])
                lo, hi = enc.t_range(i, w2)
                return [(i, enc.wall_gene(i, w2, rng.uniform(lo, max(lo, hi))))]
            j = rng.choice([k for k in self.wall_items if k != i])
            gj = genes[j]
            return [(i, enc.wall_gene(i, gj[1], gj[2])), (j, enc.wall_gene(j, wall, t))]
        _, x, y, rot = g
        if r < 0.55:
            sc = rng.choice((5.0, 20.0, 60.0))
            return [(i, enc.free_gene(i, x + rng.gauss(0, sc), y + rng.gauss(0, sc), rot))]
        if r < 0.7:
            return [(i, enc.random_gene(i, rng))]
        if r < 0.85 or len(self.free_items) < 2:
            return [(i, enc.free_gene(i, x, y, rng.choice(enc.rots[i])))]
        j = rng.choice([k for k in self.free_items if k != i])
        gj = genes[j]
        return [(i, enc.free_gene(i, gj[1], gj[2], rot)), (j, enc.free_gene(j, x, y, gj[3]))]

    def run(self, iters: int, T0: float = 3000.0, T1: float = 1.0, patience: int = 600, init=None):
        enc, rng = self.enc, self.rng
        n = len(self.ctx.items)
        genes = [None] * n
        poses = [None] * n
        for i in range(n):
            if i in self.fixed:
                poses[i] = self.fixed[i]
            else:
                genes[i] = init[i] if init is not None else enc.random_gene(i, rng)
                poses[i] = enc.decode(i, genes[i])
        cur, cur_h = self.cost(poses)
        best, best_h, best_poses = cur, cur_h, list(poses)
        if not self.movable:
            return best_poses, best_h, best
        last = 0
        for k in range(iters):
            T = T0 * (T1 / T0) ** (k / iters)
            changes = self.propose(genes, poses)
            new_poses = list(poses)
            for i, ng in changes:
                new_poses[i] = enc.decode(i, ng)
            c, h = self.cost(new_poses)
            if c <= cur or rng.random() < math.exp((cur - c) / T):
                for i, ng in changes:
                    genes[i] = ng
                poses, cur, cur_h = new_poses, c, h
                if c < best - 1e-9:
                    best, best_h, best_poses, last = c, h, list(poses), k
            if best_h <= EPS and k - last > patience:
                break
        return best_poses, best_h, best


def _steps(lo: float, hi: float, step: float):
    """lo, lo + step, ... up to hi; just the middle when the range is empty (the item is
    longer than the room: it is still placed, and inside_room reports it)."""
    if lo > hi + 1e-9:
        yield (lo + hi) / 2
        return
    t = lo
    while t <= hi + 1e-9:
        yield t
        t += step


def _candidates(enc: Encoder, i: int, step: float = 5.0, free_step: float = 20.0):
    if enc.is_wall[i]:
        for wall in enc.walls_ok[i]:
            for t in _steps(*enc.t_range(i, wall), step):
                yield enc.wall_gene(i, wall, t)
        return
    for rot in enc.rots[i]:
        (xl, xh), (yl, yh) = enc.xy_range(i, rot)
        for y in _steps(yl, yh, free_step):
            for x in _steps(xl, xh, free_step):
                yield enc.free_gene(i, x, y, rot)


def greedy_genes(ctx: Ctx, fixed: dict):
    """Largest item first; each goes to the first position where every hard rule passes
    for the items placed so far (or the least-bad position). Deterministic."""
    enc = Encoder(ctx)
    n = len(ctx.items)
    order = sorted((i for i in range(n) if i not in fixed), key=lambda i: (-(ctx.items[i].w * ctx.items[i].d), i))
    poses = [fixed.get(i) for i in range(n)]
    genes = [None] * n
    for i in order:
        best = None
        for gene in _candidates(enc, i):
            poses[i] = enc.decode(i, gene)
            pen = hard_penalty(Geo(ctx, poses, partial=True))
            if pen <= 1e-9:
                best = (0.0, gene)
                break
            if best is None or pen < best[0]:
                best = (pen, gene)
        genes[i] = best[1]
        poses[i] = enc.decode(i, best[1])
    return genes


def optimize(ctx: Ctx, fixed: dict, seed: int, iters: int = 4000, restarts: int = 6,
             min_restarts: int = 3, patience: int = 1500):
    """Best layout over several annealing restarts. After `min_restarts`, stops as
    soon as the best layout passes every hard rule."""
    rng = random.Random(seed)
    best = None
    start = greedy_genes(ctx, fixed)
    for k in range(restarts):
        # The first restart starts from the greedy layout, so the solver never ends up
        # worse than greedy; it then anneals with a cooler start to keep what greedy found.
        if k == 0:
            poses, h, c = Annealer(ctx, fixed, rng).run(iters, T0=300.0, patience=patience, init=start)
        else:
            poses, h, c = Annealer(ctx, fixed, rng).run(iters, patience=patience)
        if best is None or c < best[2]:
            best = (poses, h, c)
        if best[1] <= EPS and k + 1 >= min_restarts:
            break
    return best


# ------------------------------------------------------------------------- free space


def _blockers(ctx: Ctx, g: Geo, spec) -> list:
    """Rects the missing item may not overlap. A rug may go under anything; a flat
    mat must avoid solids; a solid item keeps the 5 cm margin and stays out of the
    floor just inside every door (its swing, or a 60 cm entry square)."""
    if spec.cat == "rug":
        return []
    if spec.flat:
        return [g.rects[i] for i in g.solid]
    out = [G.inflate(g.rects[i], MARGIN_CM) for i in g.solid]
    for o in ctx.doors:
        depth = max(BODY_CM, o.width if o.swing != "out" else 0)
        out.append(G.opening_square(o.wall, o.off, o.width, depth, ctx.W, ctx.L))
    return out


def _strip(wall: str, near: float, far: float, W: float, L: float):
    """The floor between `near` and `far` cm from a wall, along its whole length."""
    return {
        "north": (0.0, near, W, far),
        "south": (0.0, L - far, W, L - near),
        "west": (near, 0.0, far, L),
        "east": (W - far, 0.0, W - near, L),
    }[wall]


def _bed_width(a: float, b: float, bed_free) -> float:
    """Widest bed whose headboard fits in the free wall run [a, b] (body and side access
    clear) and inside one of the `bed_free` runs (foot clearance clear, no window behind it).
    bed_side_access_60: one long side free for a single bed, both from 120 cm wide.
    A single bed is under 120 cm; widths are rounded down to 5 cm, so one free side
    allows up to 115 cm."""
    single_max = DOUBLE_BED_MIN_W_CM - 5.0
    best = 0.0
    for f0, f1 in bed_free:
        lo, hi = max(a, f0), min(b, f1)
        one = max(hi - max(lo, a + BODY_CM), min(hi, b - BODY_CM) - lo)  # free side left or right
        both = min(hi, b - BODY_CM) - max(lo, a + BODY_CM)
        best = max(best, min(single_max, one), both if both >= DOUBLE_BED_MIN_W_CM else 0.0)
    return best


def _space_options(ctx: Ctx, g: Geo, spec, is_wall: bool) -> list[tuple[float, float]]:
    """Free rectangles (w, d) in 10 cm depth steps, as the rules need them.

    Wall items: w runs along a wall, and the front clearance (at least 60 cm) is kept
    free across the item. A bed instead needs 60 cm free at its foot
    (bed_foot_clearance_60) and beside it (bed_side_access_60), and its headboard may
    not cover a window (bed_not_under_window) or a door (the door's floor square
    already blocks it). Free items: any free rectangle."""
    blocks = _blockers(ctx, g, spec)
    opts = []
    max_d = int(max(ctx.W, ctx.L))
    is_bed = spec.cat == "bed"
    for D in range(10, max_d + 1, 10):
        best = 0.0
        if is_wall:
            body = MARGIN_CM + D
            front = BED_FOOT_MIN_CM if is_bed else max(BODY_CM, FRONT_CLEARANCE_CM.get(spec.cat, 0.0))
            for wall in WALLS:
                length = G.wall_length(wall, ctx.W, ctx.L)
                if body + front > (ctx.L if wall in ("north", "south") else ctx.W) + EPS:
                    continue
                if not is_bed:  # the item and its front clearance, across the item's width
                    band = G.wall_band(wall, body + front, ctx.W, ctx.L)
                    blocked = [G.rect_wall_extent(r, wall) for r in blocks if G.intersect(r, band)]
                    for a, b in G.free_runs(MARGIN_CM, length - MARGIN_CM, blocked):
                        best = max(best, b - a)
                    continue
                # The clear floor beside and at the foot of the bed only has to be free of
                # furniture (a door's swing floor is fine to walk on); the bed itself also
                # keeps the 5 cm margin and stays off door floor squares and windows.
                band = G.wall_band(wall, body, ctx.W, ctx.L)
                foot = _strip(wall, body, body + front, ctx.W, ctx.L)
                solids = [g.rects[i] for i in g.solid]
                beside = [G.rect_wall_extent(r, wall) for r in solids if G.intersect(r, band)]
                bed_only = [G.rect_wall_extent(r, wall) for r in blocks if G.intersect(r, band)]
                bed_only += [G.rect_wall_extent(r, wall) for r in solids if G.intersect(r, foot)]
                bed_only += [(o.off, o.off + o.width) for o in ctx.windows if o.wall == wall]
                for a, b in G.free_runs(MARGIN_CM, length - MARGIN_CM, beside):  # as other wall items
                    best = max(best, _bed_width(a, b, G.free_runs(a, b, bed_only)))
        else:
            for horizontal in (True, False):
                span = ctx.L if horizontal else ctx.W
                length = ctx.W if horizontal else ctx.L
                y0 = 0.0
                while y0 + D <= span + EPS:
                    band = (0.0, y0, ctx.W, y0 + D) if horizontal else (y0, 0.0, y0 + D, ctx.L)
                    blocked = [(r[0], r[2]) if horizontal else (r[1], r[3])
                               for r in blocks if G.intersect(r, band)]
                    for a, b in G.free_runs(0.0, length, blocked):
                        best = max(best, b - a)
                    y0 += 5.0
        best = math.floor(best / 5) * 5
        if best >= 10:
            opts.append((float(best), float(D)))
    pareto = [o for o in opts if not any(p[0] >= o[0] and p[1] >= o[1] and p != o for p in opts)]
    return sorted(pareto, key=lambda o: -o[0])


def fits_space(w: float, d: float, options, along_wall: bool) -> bool:
    for ow, od in options:
        if w <= ow + EPS and d <= od + EPS:
            return True
        if not along_wall and d <= ow + EPS and w <= od + EPS:
            return True
    return False


def _fit_request(ctx: Ctx, g: Geo, i: int, failed_rules, fixed: dict) -> FitRequest:
    spec = ctx.items[i]
    is_wall = spec.cat in WALL_CATS
    opts = _space_options(ctx, g, spec, is_wall)
    locked_only = Geo(ctx, [fixed.get(k) if k != i else None for k in range(len(ctx.items))], partial=True)
    room_opts = _space_options(ctx, locked_only, spec, is_wall)
    cat = spec.cat.replace("_", " ")
    req = FitRequest(i, spec.cat, None, None, f"no space for a {cat}", spec.product_id,
                     spec.w, spec.d, list(failed_rules), opts, room_opts, is_wall)
    if not opts:
        if room_opts:
            req.message = f"no space for a {cat} next to the other items"
        return req
    min_w, min_d = MIN_SIZE_CM.get(spec.cat, (0.0, 0.0))
    def real(options):  # sizes a real piece can have
        return [o for o in options if o[0] >= min_w - EPS and o[1] >= min_d - EPS]

    if not real(opts) and not real(room_opts):
        req.message = (f"no space for any {cat} here (the smallest is {min_w:.0f} x {min_d:.0f} cm): "
                       f"the room itself is too small for one")
        return req
    at_depth = [o for o in opts if o[1] >= spec.d - EPS]
    room_at_depth = [o for o in room_opts if o[1] >= spec.d - EPS and o[0] >= min_w - EPS]
    if at_depth and room_at_depth:
        mw_now = max(o[0] for o in at_depth)
        mw = min(max(o[0] for o in room_at_depth), spec.w - 1)
        if mw_now >= spec.w - EPS:
            # The free floor is big enough; the item breaks access or other rules.
            req.max_w_cm, req.max_d_cm = spec.w - 1, spec.d
            req.message = (f"need a {cat} under {spec.w:.0f} cm wide: the current one fits the free floor "
                           f"but breaks {', '.join(failed_rules) or 'the rules'}")
        else:
            # Ask for what is free next to the other items as placed: asking only for "1 cm less"
            # (the empty room's limit) makes the Stylist creep down 1 cm a round. The empty
            # room's limit is used only when nothing real fits next to the others.
            target = mw_now if mw_now >= min_w - EPS else mw
            req.max_w_cm, req.max_d_cm = target, spec.d
            req.message = (f"need a {cat} under {target:.0f} cm wide (at {spec.d:.0f} cm deep); "
                           f"{mw_now:.0f} cm is free next to the other items as placed now")
    else:
        w, d = max(real(opts) or real(room_opts), key=lambda o: o[0] * o[1])
        req.max_w_cm, req.max_d_cm = w, d
        req.message = f"need a {cat} at most {w:.0f} cm wide and {d:.0f} cm deep"
    return req


# --------------------------------------------------------------------------------- solve


def _subroom(room: dict, keep: list[int]) -> dict:
    sub = copy.deepcopy(room)
    sub["items"] = [copy.deepcopy(room["items"][i]) for i in keep]
    sub["intake"] = dict(sub.get("intake") or {})
    sub["intake"]["keep_items"] = []
    return sub


def _fixed_poses(room: dict, pinned) -> dict:
    fixed = {}
    keep = (room.get("intake") or {}).get("keep_items") or []
    keep_idx = set()
    for k in keep:
        if isinstance(k, int) and 0 <= k < len(room["items"]):
            keep_idx.add(k)
        elif isinstance(k, str):
            keep_idx.update(i for i, it in enumerate(room["items"]) if it.get("product_id") == k)
    for i, it in enumerate(room["items"]):
        placed = it.get("x_cm") is not None and it.get("y_cm") is not None
        if i in pinned and not placed:
            raise ValueError(f"pinned item {i} has no position")
        if (i in pinned or i in keep_idx) and placed:
            fixed[i] = (float(it["x_cm"]), float(it["y_cm"]), float(it.get("rotation_deg") or 0.0))
    return fixed


def _write(room: dict, poses, outcomes) -> dict:
    out = copy.deepcopy(room)
    for it, p in zip(out["items"], poses):
        if p is None:
            continue
        it["x_cm"], it["y_cm"] = round(p[0], 2), round(p[1], 2)
        it["rotation_deg"] = round(p[2] % 360.0, 4)
    out["checks"] = to_checks(outcomes)
    return out


def _solve_subset(room, keep, fixed, seed, iters, restarts):
    """Solve with only the items in `keep`; returns (passes, full-index poses, geo)."""
    sub = _subroom(room, keep)
    sctx = Ctx(sub)
    sfixed = {k: fixed[i] for k, i in enumerate(keep) if i in fixed}
    poses, _, _ = optimize(sctx, sfixed, seed, iters, restarts, min_restarts=1, patience=300)
    ok = all_pass(evaluate(sctx, poses))
    return ok, poses, Geo(sctx, poses), sub


def diagnose(room: dict, fixed: dict, failed_rules, seed: int = 0, iters: int = 2000, restarts: int = 3,
             too_big=()):
    """Which item(s) do not fit? Drop items one at a time in DROP_ORDER and re-solve.
    Locked items (pinned / keep_items) are never dropped. Items in `too_big` cannot stand
    inside the room at all: they are dropped first, and asked for whatever else is needed.
    Returns (requests, notes)."""
    n = len(room["items"])
    locked = set(fixed)
    order = [i for cat in DROP_ORDER for i in range(n)
             if room["items"][i]["category"] == cat and i not in locked and i not in too_big]
    order += [i for i in range(n) if i not in order and i not in locked and i not in too_big]
    notes = []
    if too_big:
        return _diagnose_from(room, fixed, failed_rules, seed, iters, restarts, list(too_big), order, notes)
    tried_cats = set()
    for i in order:
        # identical items (same product, same category) give the same answer: try one
        key = (room["items"][i]["category"], room["items"][i]["product_id"])
        if key in tried_cats:
            continue
        tried_cats.add(key)
        keep = [k for k in range(n) if k != i]
        ok, _, geo, _ = _solve_subset(room, keep, fixed, seed, iters, restarts)
        if ok:
            return [_fit_request(Ctx(room), _lift(geo, keep, n, Ctx(room)), i, failed_rules, fixed)], notes
    return _diagnose_from(room, fixed, failed_rules, seed, iters, restarts, [], order, notes)


def _diagnose_from(room, fixed, failed_rules, seed, iters, restarts, must, order, notes):
    """Drop `must`, then more items cumulatively until the rest passes; then put back what
    is not needed (never the `must` items)."""
    n = len(room["items"])
    dropped = list(must)
    keep = [k for k in range(n) if k not in dropped]
    ok = bool(must) and _solve_subset(room, keep, fixed, seed, iters, restarts)[0]
    for i in ([] if ok else order):
        dropped.append(i)
        keep = [k for k in range(n) if k not in dropped]
        ok, _, _, _ = _solve_subset(room, keep, fixed, seed, iters, restarts)
        if ok:
            break
    else:
        if not ok:
            notes.append("no combination of movable items passes: the locked items or the room itself "
                         "break the rules (" + ", ".join(failed_rules) + ")")
            return [_fit_request(Ctx(room), Geo(Ctx(room), [fixed.get(k) for k in range(n)], partial=True),
                                 i, failed_rules, fixed) for i in must], notes
    for i in [k for k in reversed(dropped[:-1]) if k not in must]:
        trial = [k for k in dropped if k != i]
        keep = [k for k in range(n) if k not in trial]
        ok, _, _, _ = _solve_subset(room, keep, fixed, seed, iters, restarts)
        if ok:
            dropped = trial
    keep = [k for k in range(n) if k not in dropped]
    ok, _, geo, _ = _solve_subset(room, keep, fixed, seed, iters, restarts)
    ctx = Ctx(room)
    full_geo = _lift(geo, keep, n, ctx)
    notes.append(f"{len(dropped)} items must change together: " + ", ".join(str(i) for i in dropped))
    return [_fit_request(ctx, full_geo, i, failed_rules, fixed) for i in sorted(dropped)], notes


def _lift(sub_geo: Geo, keep, n, ctx: Ctx) -> Geo:
    poses = [None] * n
    for k, i in enumerate(keep):
        poses[i] = sub_geo.layout[k]
    return Geo(ctx, poses, partial=True)


def _bed_group(ctx: Ctx, poses: list, b: int) -> tuple[list[int], int, float]:
    """The bed, its nightstands, the rug under it and what stands on the nightstands; the axis along the
    headboard wall (0 = x, 1 = y) and how far the bed is from the middle of that wall (cm, signed)."""
    wall = back_wall(poses[b])
    along = 0 if wall in ("north", "south") else 1               # x along north/south walls, y along east/west
    shift = (ctx.W if along == 0 else ctx.L) / 2 - poses[b][along]
    bed_rect = ctx.rect(b, poses[b])
    group = [b]
    for j, s in enumerate(ctx.items):
        if j == b or poses[j] is None:
            continue
        r = ctx.rect(j, poses[j])
        if s.cat == "nightstand" and back_wall(poses[j]) == wall \
                and G.rect_gap(r, bed_rect) <= NIGHTSTAND_MAX_GAP_CM + MARGIN_CM:
            group.append(j)
        elif s.flat and bed_rect[0] <= poses[j][0] <= bed_rect[2] and bed_rect[1] <= poses[j][1] <= bed_rect[3]:
            group.append(j)                                         # the rug under the bed
    group += [i for i, host in surfaces_in_use(ctx, poses).items() if host in group]
    return group, along, shift


def _moved(poses: list, group: list[int], along: int, shift: float) -> list:
    out = list(poses)
    for j in group:
        p = list(out[j])
        p[along] = round((p[along] + shift) / SNAP) * SNAP
        out[j] = tuple(p)
    return out


def off_centre_beds(ctx: Ctx, poses: list, fixed: dict) -> list[int]:
    """Beds that can move (not pinned, nor their nightstands) and are not in the middle of their wall."""
    out = []
    for b, spec in enumerate(ctx.items):
        if spec.cat != "bed" or poses[b] is None or b in fixed or back_wall(poses[b]) is None:
            continue
        group, _, shift = _bed_group(ctx, poses, b)
        if abs(shift) > BED_CENTRE_TOLERANCE_CM and not any(j in fixed for j in group):
            out.append(b)
    return out


def centre_beds(ctx: Ctx, poses: list, fixed: dict) -> list:
    """Moves each bed to the middle of its headboard wall, with its nightstands, what stands on them and the
    rug under it, all together along the wall. Kept only if every hard rule still passes (or the layout
    was failing anyway and gets no worse); else tries 3/4, 1/2 and 1/4 of the way, then leaves it."""
    poses = list(poses)
    for b in off_centre_beds(ctx, poses, fixed):
        group, along, shift = _bed_group(ctx, poses, b)
        before = evaluate(ctx, poses, soft=False)
        was_ok, before_pen = all_pass(before), sum(o.penalty for o in before)
        for part in (1.0, 0.75, 0.5, 0.25):
            trial = _moved(poses, group, along, shift * part)
            after = evaluate(ctx, trial, soft=False)
            if all_pass(after) or (not was_ok and sum(o.penalty for o in after) <= before_pen):
                poses = trial
                break
    return poses


def centre_beds_again(ctx: Ctx, poses: list, fixed: dict, seed: int, iters: int, restarts: int) -> list:
    """If a bed is still off the middle (something was in the way), pin the bed group in the middle and
    place everything else again around it. Used only if that layout passes every hard rule."""
    for b in off_centre_beds(ctx, poses, fixed):
        group, along, shift = _bed_group(ctx, poses, b)
        moved = _moved(poses, group, along, shift)
        pinned = {**fixed, **{j: moved[j] for j in group}}
        trial, _, _ = optimize(ctx, pinned, seed, max(500, iters // 2), max(1, restarts // 2))   # lighter: the bed is fixed
        if all_pass(evaluate(ctx, trial, soft=False)):
            poses = trial
    return poses


def rug_under_beds(ctx: Ctx, poses: list, fixed: dict) -> list:
    """Each bed gets a rug (not pinned by the user) exactly in its middle: the rug's long side across the
    bed, covering the bed from a third below the headboard and reaching past its foot, so it shows evenly
    on both sides and at the foot (guidelines.rug_under_anchor). Kept only if every hard rule still passes
    (or the layout was failing anyway and gets no worse); else the rug stays where the search put it."""
    poses = list(poses)
    rugs = [i for i, s in enumerate(ctx.items) if s.cat == "rug" and poses[i] is not None and i not in fixed]
    beds = [i for i, s in enumerate(ctx.items) if s.cat == "bed" and poses[i] is not None]
    for b, r in zip(beds, rugs):
        bed, rug = ctx.items[b], ctx.items[r]
        bx, by, brot = poses[b]
        long_across = rug.w >= rug.d                       # the rug's long side lies across the bed
        rot = (brot + (0 if long_across else 90)) % 360
        along_bed = rug.d if long_across else rug.w        # the rug's size along the bed
        ly = -bed.d / 2 + bed.d / 3 + along_bed / 2         # bed frame: headboard at -d/2, foot at +d/2
        rad = math.radians(brot)
        x, y = bx - ly * math.sin(rad), by + ly * math.cos(rad)
        # inside the room (a big rug may stop at the wall instead of passing the foot)
        hw, hd = (rug.w / 2, rug.d / 2) if rot % 180 == 0 else (rug.d / 2, rug.w / 2)
        x = min(max(x, hw), ctx.W - hw)
        y = min(max(y, hd), ctx.L - hd)
        before = evaluate(ctx, poses, soft=False)
        trial = list(poses)
        trial[r] = (x, y, rot)
        after = evaluate(ctx, trial, soft=False)
        if all_pass(after) or (not all_pass(before)
                               and sum(o.penalty for o in after) <= sum(o.penalty for o in before)):
            poses = trial
    return poses


# ---------------------------------------------------------------------------
# Majlis: seating along the walls, facing the middle (a sofa with its back to the room looked wrong)
# ---------------------------------------------------------------------------

_BACK_ROT = {"north": 0, "east": 90, "south": 180, "west": 270}          # back on that wall, facing in
_OPPOSITE = {"north": "south", "south": "north", "east": "west", "west": "east"}
_SIDES = {"north": ("west", "east"), "south": ("west", "east"), "east": ("north", "south"),
          "west": ("north", "south")}
_MAJLIS_STEP_CM = 10.0                     # moving along a wall to get past a door: this much at a time


def _on_wall(ctx: Ctx, i: int, wall: str, along: float) -> tuple[float, float, float]:
    """Item i with its back against `wall` (1 cm off it), its middle `along` that wall from its west/north end."""
    s = ctx.items[i]
    gap = s.d / 2 + 1.0
    if wall == "north":
        return along, gap, 0
    if wall == "south":
        return along, ctx.L - gap, 180
    if wall == "west":
        return gap, along, 270
    return ctx.W - gap, along, 90


def _wall_of(ctx: Ctx, pose) -> str | None:
    """The wall the item's back is against (within AGAINST_WALL_MAX_GAP_CM), else None."""
    wall = back_wall(pose)
    if wall is None:
        return None
    x, y, _ = pose
    return wall if {"north": y, "south": ctx.L - y, "west": x, "east": ctx.W - x}[wall] < 200 else None


def _ok(ctx: Ctx, layout: list) -> bool:
    """Every hard rule passes for the pieces placed so far (the others are lifted out while arranging)."""
    return all_pass(evaluate(ctx, layout, partial=True, soft=False))


def _try_on_wall(ctx: Ctx, poses: list, i: int, wall: str) -> list | None:
    """Item i on `wall`: in its middle if every hard rule passes, else the nearest spot along it that does."""
    s = ctx.items[i]
    length = ctx.W if wall in ("north", "south") else ctx.L
    lo, hi = s.w / 2 + 1.0, length - s.w / 2 - 1.0
    if lo > hi:
        return None
    mid = length / 2
    k = 0
    while True:
        offsets = [0.0] if k == 0 else [k * _MAJLIS_STEP_CM, -k * _MAJLIS_STEP_CM]
        if all(not (lo <= mid + o <= hi) for o in offsets):
            return None
        for o in offsets:
            if lo <= mid + o <= hi:
                trial = list(poses)
                trial[i] = _on_wall(ctx, i, wall, mid + o)
                if _ok(ctx, trial):
                    return trial
        k += 1


def arrange_majlis(ctx: Ctx, poses: list, fixed: dict) -> list:
    """In a majlis the sofas line the walls and face the middle: the main (widest) sofa in the middle of its
    wall (the search put it on the longest free one), the second on the opposite wall facing it, a third and
    fourth on the side walls (a U). Then the coffee table in the middle of the seating, the rug centred under
    it, and a floor lamp beside the main sofa's end. Every move must keep all hard rules (door swing,
    windows, nothing overlapping); a move that cannot is skipped and that piece stays where the search put
    it. Pieces the user pinned are never moved."""
    if ctx.rtype != "majlis" or not all_pass(evaluate(ctx, poses, soft=False)):
        return poses
    sofas = sorted((i for i, s in enumerate(ctx.items) if s.cat == "sofa" and poses[i] is not None),
                   key=lambda i: -ctx.items[i].w)
    if not sofas:
        return poses
    start = list(poses)
    # lift every piece that will be arranged out of the room, then put them back one by one
    lifted = [i for i, s in enumerate(ctx.items) if poses[i] is not None and i not in fixed
              and (s.cat in ("sofa", "table", "rug", "decor") or (s.cat == "lighting" and not is_tabletop(s)))]
    poses = [None if i in lifted else p for i, p in enumerate(poses)]
    main = sofas[0]
    main_wall = _wall_of(ctx, start[main]) or max(("north", "south", "east", "west"), key=lambda w: ctx.W if w in ("north", "south") else ctx.L)
    side_a, side_b = _SIDES[main_wall]
    # the side wall with more room first (the other one may have the door)
    sides = sorted((side_a, side_b), key=lambda w: sum(1 for o in ctx.ops if o.wall == w))
    plan = [main_wall, _OPPOSITE[main_wall], *sides]
    used: set[str] = set()
    for i in sofas:
        if i in fixed:
            used.add(_wall_of(ctx, poses[i]) or "")
            continue
        for wall in plan:
            if wall in used:
                continue
            trial = _try_on_wall(ctx, poses, i, wall)
            if trial is not None:
                poses, _ = trial, used.add(wall)
                break
    if poses[main] is None:
        return start                          # the main sofa found no wall: keep the search's layout
    poses = _table_and_rug_in_middle(ctx, poses, fixed, [i for i in sofas if poses[i] is not None], main, start)
    poses = _lamp_by_sofa(ctx, poses, fixed, main)
    # what is left (decor, a piece that found no new spot): on the table it stood on, where the search put it,
    # or in a free corner (place_on_surfaces then settles small decor on a surface)
    tables = [j for j, s in enumerate(ctx.items) if s.cat == "table" and poses[j] is not None]
    for i in lifted:
        if poses[i] is not None:
            continue
        s = ctx.items[i]
        hw, hd = s.w / 2 + 1.0, s.d / 2 + 1.0
        corners = [(hw, hd), (ctx.W - hw, hd), (hw, ctx.L - hd), (ctx.W - hw, ctx.L - hd)]
        spots = ([poses[j] for j in tables] if is_tabletop(s) else []) + [start[i]] + [(x, y, 0) for x, y in corners]
        for spot in spots:
            trial = list(poses)
            trial[i] = spot
            if _ok(ctx, trial):
                poses = trial
                break
    return poses if all_pass(evaluate(ctx, poses, soft=False)) else start


# a coffee table in front of a sofa with nobody facing it: this far from the sofa's front (legroom)
TABLE_FROM_SOFA_CM = 45.0


def _seating_middle(ctx: Ctx, poses: list, sofas: list[int], main: int, table_d: float) -> tuple[float, float]:
    """Where the coffee table goes: on each axis, halfway between the fronts of two sofas facing each other;
    in front of the main sofa (TABLE_FROM_SOFA_CM away) when nobody sits opposite it; across, the middle of
    the main sofa (or between the side sofas)."""
    fronts: dict[str, float] = {}
    for i in sofas:
        wall = _wall_of(ctx, poses[i])
        if wall is None:
            continue
        x, y, _ = poses[i]
        d = ctx.items[i].d
        fronts[wall] = {"north": y + d / 2, "south": y - d / 2, "west": x + d / 2, "east": x - d / 2}[wall]
    main_wall = _wall_of(ctx, poses[main]) or "north"
    mx, my, _ = poses[main]
    toward = {"north": 1.0, "west": 1.0, "south": -1.0, "east": -1.0}[main_wall]
    opp = _OPPOSITE[main_wall]
    if opp in fronts:
        depth_pos = (fronts[main_wall] + fronts[opp]) / 2
    else:
        depth_pos = fronts[main_wall] + toward * (TABLE_FROM_SOFA_CM + table_d / 2)
    a, b = _SIDES[main_wall]
    across = (fronts[a] + fronts[b]) / 2 if a in fronts and b in fronts else (mx if main_wall in ("north", "south") else my)
    return (across, depth_pos) if main_wall in ("north", "south") else (depth_pos, across)


def _table_and_rug_in_middle(ctx: Ctx, poses: list, fixed: dict, sofas: list[int], main: int, start: list) -> list:
    tables = [i for i, s in enumerate(ctx.items) if s.cat == "table" and start[i] is not None and i not in fixed]
    rugs = [i for i, s in enumerate(ctx.items) if s.cat == "rug" and start[i] is not None and i not in fixed]
    main_wall = _wall_of(ctx, poses[main])
    rot = poses[main][2] % 180
    table_d = ctx.items[tables[0]].d if tables else 0.0
    cx, cy = _seating_middle(ctx, poses, sofas, main, table_d)
    if tables:
        trial = list(poses)
        trial[tables[0]] = (cx, cy, rot)
        if _ok(ctx, trial):
            poses = trial
    if rugs:
        r = rugs[0]
        rug = ctx.items[r]
        along_x = main_wall in ("north", "south", None)          # the rug's long side along the main sofa
        rrot = 0 if (rug.w >= rug.d) == along_x else 90
        hw, hd = (rug.w / 2, rug.d / 2) if rrot == 0 else (rug.d / 2, rug.w / 2)
        trial = list(poses)
        trial[r] = (min(max(cx, hw), ctx.W - hw), min(max(cy, hd), ctx.L - hd), rrot)
        if _ok(ctx, trial):
            poses = trial
    return poses


def _lamp_by_sofa(ctx: Ctx, poses: list, fixed: dict, main: int) -> list:
    """A floor lamp against the wall, just beside one end of the main sofa (guidelines.lamp_near_seat)."""
    lamps = [i for i, s in enumerate(ctx.items) if s.cat == "lighting" and poses[i] is None and i not in fixed
             and not is_tabletop(s)]
    wall = _wall_of(ctx, poses[main])
    if not lamps or wall is None:
        return poses
    x, y, _ = poses[main]
    along = x if wall in ("north", "south") else y
    for lamp in lamps:
        reach = ctx.items[main].w / 2 + max(ctx.items[lamp].w, ctx.items[lamp].d) / 2 + 8.0
        for side in (1, -1):
            trial = list(poses)
            lx, ly, _ = _on_wall(ctx, lamp, wall, along + side * reach)
            trial[lamp] = (lx, ly, 0)
            if _ok(ctx, trial):
                poses = trial
                break
    return poses


# A table lamp stands on a nightstand or a desk (where you read); decor may also go on a table or TV unit.
LAMP_SURFACES = ("nightstand", "desk")


def place_on_surfaces(ctx: Ctx, poses: list, fixed: dict) -> list:
    """Puts each table lamp / small decor piece on top of a surface: a nightstand first, then a desk,
    TV unit or table (a lamp: a nightstand or desk only), one piece per surface, in the middle of it and turned like it. Pieces the user
    pinned stay where they are; a piece with no free surface stays on the floor where the search put it."""
    poses = list(poses)
    hosts = sorted((j for j, s in enumerate(ctx.items) if s.cat in SURFACE_CATS and poses[j] is not None),
                   key=lambda j: SURFACE_CATS.index(ctx.items[j].cat))
    used = {used_j for i, used_j in surfaces_in_use(ctx, poses).items() if i in fixed}
    pieces = [i for i, s in enumerate(ctx.items) if is_tabletop(s) and i not in fixed]
    pieces.sort(key=lambda i: ctx.items[i].cat != "lighting")          # lamps choose first
    for i in pieces:
        s = ctx.items[i]
        for j in hosts:
            host = ctx.items[j]
            if j in used or max(s.w, s.d) > max(host.w, host.d) or min(s.w, s.d) > min(host.w, host.d):
                continue
            if s.cat == "lighting" and host.cat not in LAMP_SURFACES:
                continue                     # a lamp on a nightstand or desk, never on the coffee table
            hx, hy, hrot = poses[j]
            poses[i] = (hx, hy, hrot)
            used.add(j)
            break
    return poses


def solve(room: dict, pinned=frozenset(), seed: int = 0, *, iters: int = 4000, restarts: int = 6,
          diagnose_failures: bool = True) -> dict:
    """Place every item. Returns {"room", "outcomes", "fit_requests", "time_s", "notes"}.

    `room` is not modified; the returned room is a copy in which only x_cm, y_cm,
    rotation_deg and checks differ.
    """
    t0 = time.perf_counter()
    pinned = set(pinned)
    ctx = Ctx(room)
    fixed = _fixed_poses(room, pinned)
    poses, _, _ = optimize(ctx, fixed, seed, iters, restarts)
    notes = []
    # An item that cannot stand inside the room at all stays unplaced (null), so the
    # returned room still passes contract validation; inside_room then fails for it.
    for i, pz in enumerate(poses):
        if pz is None or i in fixed:
            continue
        r = ctx.rect(i, pz)
        if r[0] < -EPS or r[1] < -EPS or r[2] > ctx.W + EPS or r[3] > ctx.L + EPS:
            poses[i] = None
            notes.append(f"{ctx.items[i].cat}[{i}] does not fit inside the room: left unplaced")
    poses = centre_beds(ctx, poses, fixed)         # the bed in the middle of its wall, its nightstands with it
    poses = centre_beds_again(ctx, poses, fixed, seed, iters, restarts)   # something in the way: re-place the rest
    poses = rug_under_beds(ctx, poses, fixed)      # the rug in the middle of the bed, past its foot
    poses = arrange_majlis(ctx, poses, fixed)      # majlis: sofas along the walls facing in, table and rug between
    poses = place_on_surfaces(ctx, poses, fixed)   # table lamps and small decor go on the nightstands
    outcomes = evaluate(ctx, poses, measure=True)
    requests = []
    if not all_pass(outcomes) and diagnose_failures:
        failed = [o.id for o in outcomes if o.applies and o.level == "hard" and not o.passed]
        too_big = [i for i in range(len(poses)) if poses[i] is None and i not in fixed]
        requests, more = diagnose(room, fixed, failed, seed, too_big=too_big)
        notes += more
    return {
        "room": _write(room, poses, outcomes),
        "outcomes": outcomes,
        "fit_requests": requests,
        "notes": notes,
        "time_s": round(time.perf_counter() - t0, 3),
    }


def check(room: dict):
    from .rules import check as _check
    return _check(room)
