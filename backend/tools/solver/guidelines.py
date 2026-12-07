"""Soft rules: good design practice. The solver tries to meet them (weighted in its
cost), and they are reported, but they never decide `checks.all_rules_pass`.

Each is a pure function (Geo) -> RuleOutcome with level="soft". The penalty is 0
inside the tolerance and grows with the distance from it, in cm where possible.

Owner: Person 4 (Space)
"""
from __future__ import annotations

import math

from . import geometry as G
from .design_rules import (BED_SIDE_COMFORT_CM, BED_SIDE_ZONE_CM, DECOR_WALL_GAP_CM, LAMP_NEAR_SEAT_CM, LAMP_WALL_GAP_CM,
                           MAIN_PATH_CM, NIGHTSTAND_TOL_CM, RUG_ANCHOR_TOL_CM, SEATING_MAX_SPAN_CM,
                           SOFT_WEIGHTS)
from .geometry import EPS
from .rules import MARGIN_CM, Geo, RuleOutcome, _name, back_wall, coffee_tables, role, use_sides, walk_reach


def _soft(rule_id, pen, det, measured=None, applies=True) -> RuleOutcome:
    passed = pen <= EPS
    return RuleOutcome(rule_id, applies, passed, 0.0 if passed else round(pen, 3),
                       "; ".join(det) if det else ("ok" if passed else ""), measured, "soft")


def _na(rule_id, why) -> RuleOutcome:
    return RuleOutcome(rule_id, False, True, 0.0, why, None, "soft")


def _placed(g: Geo, cats):
    """Placed items of these categories on the floor (a lamp on a nightstand is not on the floor)."""
    return [i for i, s in enumerate(g.ctx.items) if s.cat in cats and g.layout[i] is not None and i not in g.on_top]


def main_path_90(g: Geo) -> RuleOutcome:
    """A comfortable 90 cm path from the door to the bed and the seating."""
    ctx = g.ctx
    main = _placed(g, ("bed", "sofa"))
    if not ctx.doors or not main:
        return _na("main_path_90", "no door or no bed/sofa")
    door_ok, bad, _, _ = walk_reach(g, MAIN_PATH_CM)
    bad = [i for i in main if i in bad or not door_ok]
    return _soft("main_path_90", float(len(bad)),
                 [f"no {MAIN_PATH_CM:.0f} cm path to {_name(ctx, i)}" for i in bad])


def _free_beyond(g: Geo, i: int, side: str, skip_head: float, head_side: str) -> float:
    """Free floor beyond one side of item i, over the part of that side away from the head."""
    ctx, r = g.ctx, g.rects[i]
    x0, y0, x1, y1 = r
    # span along the side, minus the head end (where nightstands stand)
    if side in ("E", "W"):
        a0, a1 = y0, y1
        if head_side == "N":
            a0 += skip_head
        elif head_side == "S":
            a1 -= skip_head
    else:
        a0, a1 = x0, x1
        if head_side == "W":
            a0 += skip_head
        elif head_side == "E":
            a1 -= skip_head
    limit = {"E": ctx.W - x1, "W": x0, "S": ctx.L - y1, "N": y0}[side]
    for j in g.solid:
        if j == i:
            continue
        s = g.rects[j]
        if side in ("E", "W"):
            if G.span_overlap(a0, a1, s[1], s[3]) <= EPS:
                continue
            d = s[0] - x1 if side == "E" else x0 - s[2]
        else:
            if G.span_overlap(a0, a1, s[0], s[2]) <= EPS:
                continue
            d = s[1] - y1 if side == "S" else y0 - s[3]
        if d >= -EPS:
            limit = min(limit, d)
    return limit


def bed_side_space_75(g: Geo) -> RuleOutcome:
    ctx = g.ctx
    beds = _placed(g, ("bed",))
    if not beds:
        return _na("bed_side_space_75", "no bed")
    pen, det, measured = 0.0, [], None
    for b in beds:
        card = G.cardinal(g.layout[b][2])
        if card is None:
            continue
        sides, mode = use_sides(ctx.items[b], g.layout[b][2])
        head = {0: "N", 90: "E", 180: "S", 270: "W"}[card]
        gaps = [_free_beyond(g, b, s, 60.0, head) for s in sides]
        short = [max(0.0, BED_SIDE_COMFORT_CM - x) for x in gaps]
        p = sum(short) if mode == "all" else min(short)
        measured = round(min(gaps) if mode == "all" else max(gaps), 1)
        pen += p
        if p > EPS:
            det.append(f"{_name(ctx, b)} has {measured:.0f} cm beside it (comfortable: {BED_SIDE_COMFORT_CM:.0f})")
    return _soft("bed_side_space_75", pen, det, measured)


def bed_not_under_ac(g: Geo) -> RuleOutcome:
    ctx = g.ctx
    beds = _placed(g, ("bed",))
    acs = [o for o in ctx.ops if o.kind == "ac"]
    if not beds or not acs:
        return _na("bed_not_under_ac", "no bed or no AC")
    pen, det = 0.0, []
    for b in beds:
        card = G.cardinal(g.layout[b][2])
        if card is None:
            continue
        wall = G.BACK_WALL[card]
        a0, a1 = G.rect_wall_extent(g.rects[b], wall)
        for o in acs:
            if o.wall == wall and G.span_overlap(a0, a1, o.off, o.off + o.width) > EPS:
                pen += 1
                det.append(f"the AC blows straight onto the head of {_name(ctx, b)}")
    return _soft("bed_not_under_ac", pen, det)


def nightstands_by_bed(g: Geo) -> RuleOutcome:
    ctx, lay = g.ctx, g.layout
    beds = _placed(g, ("bed",))
    ns = _placed(g, ("nightstand",))
    if not beds or not ns:
        return _na("nightstands_by_bed", "no bed or no nightstand")
    b = beds[0]
    bx, by, brot = lay[b]
    bs = ctx.items[b]
    back = G.bearing_vec(brot)
    lat = (math.cos(math.radians(brot)), math.sin(math.radians(brot)))
    pen, det, signs = 0.0, [], []
    for i in ns:
        nx, ny, _ = lay[i]
        fx, fy = ctx.fp(i, lay[i][2])
        n_lat, n_back = (fx, fy) if abs(lat[0]) > 0.5 else (fy, fx)
        rx, ry = nx - bx, ny - by
        u = rx * lat[0] + ry * lat[1]
        v = rx * back[0] + ry * back[1]
        dev = abs(abs(u) - (bs.w / 2 + MARGIN_CM + n_lat / 2)) + abs(v - (bs.d / 2 - n_back / 2))
        if dev > NIGHTSTAND_TOL_CM:
            pen += dev - NIGHTSTAND_TOL_CM
            det.append(f"{_name(ctx, i)} is {dev:.0f} cm from its place beside the bed head")
        signs.append(u >= 0)
    if len(signs) == 2 and signs[0] == signs[1]:
        pen += 100
        det.append("both nightstands are on the same side of the bed")
    return _soft("nightstands_by_bed", pen, det)


def tv_no_window_glare(g: Geo) -> RuleOutcome:
    """A window on the wall the screen faces reflects in it."""
    ctx = g.ctx
    tvs = _placed(g, ("tv_unit",))
    if not tvs or not ctx.windows:
        return _na("tv_no_window_glare", "no tv or no window")
    pen, det = 0.0, []
    for t in tvs:
        card = G.cardinal(g.layout[t][2])
        if card is None:
            continue
        facing_wall = G.BACK_WALL[(card + 180) % 360]
        a0, a1 = G.rect_wall_extent(g.rects[t], facing_wall)
        for o in ctx.windows:
            if o.wall == facing_wall and G.span_overlap(a0 - 50, a1 + 50, o.off, o.off + o.width) > EPS:
                pen += 1
                det.append(f"the {o.wall} window is opposite {_name(ctx, t)} and will reflect in the screen")
    return _soft("tv_no_window_glare", pen, det)


def seating_conversation(g: Geo) -> RuleOutcome:
    ctx, lay = g.ctx, g.layout
    sofas = _placed(g, ("sofa",))
    if ctx.rtype != "majlis" or len(sofas) < 2:
        return _na("seating_conversation", "fewer than two sofas in a majlis")
    span = max(math.hypot(lay[a][0] - lay[b][0], lay[a][1] - lay[b][1])
               for a in sofas for b in sofas if a < b)
    pen = max(0.0, span - SEATING_MAX_SPAN_CM)
    return _soft("seating_conversation", pen,
                 [f"sofas are {span:.0f} cm apart (max {SEATING_MAX_SPAN_CM:.0f} to talk)"] if pen else [],
                 round(span, 1))


def lamp_near_seat(g: Geo) -> RuleOutcome:
    """A floor lamp stands against a wall, beside the head of the bed or the end of a sofa
    (where you read), not out in the floor."""
    ctx, lay = g.ctx, g.layout
    lamps, seats = _placed(g, ("lighting",)), _placed(g, ("bed", "sofa"))
    if not lamps or not seats:
        return _na("lamp_near_seat", "no lamp or no bed/sofa")
    anchors = []
    for s in seats:
        x, y, rot = lay[s]
        sp = ctx.items[s]
        lat = (math.cos(math.radians(rot)), math.sin(math.radians(rot)))
        back = G.bearing_vec(rot)
        # bed: beside the head; sofa: beside each arm (its back sits on the wall)
        bx, by = (x + back[0] * sp.d / 2, y + back[1] * sp.d / 2) if sp.cat == "bed" else (x, y)
        for sign in (-1, 1):
            # beside a bed the first 50 cm is for nightstands only, so the lamp goes just past it
            off = sp.w / 2 + (BED_SIDE_ZONE_CM + 20 if sp.cat == "bed" else 25)
            anchors.append((bx + sign * lat[0] * off, by + sign * lat[1] * off))
    pen, det = 0.0, []
    for i in lamps:
        x, y, _ = lay[i]
        r = g.rects[i]
        d = min(math.hypot(x - ax, y - ay) for ax, ay in anchors)
        wall = min(r[0], r[1], ctx.W - r[2], ctx.L - r[3])
        p = max(0.0, d - LAMP_NEAR_SEAT_CM) + max(0.0, wall - LAMP_WALL_GAP_CM)
        if p > EPS:
            pen += p
            det.append(f"{_name(ctx, i)} is {d:.0f} cm from the bed head / sofa end and {wall:.0f} cm from a wall")
    return _soft("lamp_near_seat", pen, det)


def decor_against_wall(g: Geo) -> RuleOutcome:
    ctx = g.ctx
    decor = _placed(g, ("decor",))
    if not decor:
        return _na("decor_against_wall", "no decor")
    pen, det = 0.0, []
    for i in decor:
        r = g.rects[i]
        d = min(r[0], r[1], ctx.W - r[2], ctx.L - r[3])
        if d > DECOR_WALL_GAP_CM:
            pen += d - DECOR_WALL_GAP_CM
            det.append(f"{_name(ctx, i)} stands {d:.0f} cm from the nearest wall")
    return _soft("decor_against_wall", pen, det)


def rug_under_anchor(g: Geo) -> RuleOutcome:
    ctx, lay = g.ctx, g.layout
    rugs = _placed(g, ("rug",))
    if not rugs:
        return _na("rug_under_anchor", "no rug")
    beds, tables, sofas = _placed(g, ("bed",)), _placed(g, ("table",)), _placed(g, ("sofa",))
    pen, det = 0.0, []
    for i in rugs:
        if beds:
            # Bedroom: the rug covers the lower two thirds of the bed (the head third and
            # the nightstands can stay off it). Penalty = uncovered part, in cm of bed length.
            b = beds[0]
            br, rr = g.rects[b], g.rects[i]
            card = G.cardinal(lay[b][2])
            x0, y0, x1, y1 = br
            third_y, third_x = (y1 - y0) / 3, (x1 - x0) / 3
            zone = {0: (x0, y0 + third_y, x1, y1), 180: (x0, y0, x1, y1 - third_y),
                    90: (x0, y0, x1 - third_x, y1), 270: (x0 + third_x, y0, x1, y1)}.get(card, br)
            za = (zone[2] - zone[0]) * (zone[3] - zone[1])
            covered = G.overlap_area(zone, rr)
            width = ctx.items[b].w
            miss = (za - covered) / width if width else 0.0
            if miss > RUG_ANCHOR_TOL_CM / 3:
                pen += miss
                det.append(f"{_name(ctx, i)} leaves {miss:.0f} cm of the lower bed uncovered")
            continue
        elif tables:
            tx, ty = lay[tables[0]][0], lay[tables[0]][1]
        elif sofas:
            tx = sum(lay[k][0] for k in sofas) / len(sofas)
            ty = sum(lay[k][1] for k in sofas) / len(sofas)
        else:
            continue
        d = math.hypot(lay[i][0] - tx, lay[i][1] - ty)
        if d > RUG_ANCHOR_TOL_CM:
            pen += d - RUG_ANCHOR_TOL_CM
            det.append(f"{_name(ctx, i)} is {d:.0f} cm off the centre of the bed / seating")
    return _soft("rug_under_anchor", pen, det)


# ------------------------------------------- designer preferences from the team solver


def bed_centred_on_wall(g: Geo) -> RuleOutcome:
    ctx = g.ctx
    beds = _placed(g, ("bed",))
    if not beds:
        return _na("bed_centred_on_wall", "no bed")
    pen, det = 0.0, []
    for b in beds:
        wall = back_wall(g.layout[b])
        if wall is None:
            continue
        wl = G.wall_length(wall, ctx.W, ctx.L)
        a0, a1 = G.rect_wall_extent(g.rects[b], wall)
        off = abs((a0 + a1) / 2 - wl / 2)
        pen += off / wl
        if off > 10:
            det.append(f"{_name(ctx, b)} is {off:.0f} cm off the centre of the {wall} wall")
    return _soft("bed_centred_on_wall", pen, det)


def bed_away_from_door(g: Geo) -> RuleOutcome:
    """Not on the door wall, and not straight in line with the door."""
    ctx = g.ctx
    beds = _placed(g, ("bed",))
    if not beds or not ctx.doors:
        return _na("bed_away_from_door", "no bed or no door")
    pen, det = 0.0, []
    deep = max(ctx.W, ctx.L)
    for b in beds:
        wall = back_wall(g.layout[b])
        for o in ctx.doors:
            if o.wall == wall:
                pen += 20
                det.append(f"{_name(ctx, b)} is on the door wall")
            if G.overlap_area(g.rects[b], G.opening_square(o.wall, o.off, o.width, deep, ctx.W, ctx.L)) > EPS:
                pen += 15
                det.append(f"{_name(ctx, b)} is straight in line with the door")
    return _soft("bed_away_from_door", pen, det)


def sofa_on_longest_wall(g: Geo) -> RuleOutcome:
    ctx = g.ctx
    sofas = _placed(g, ("sofa",))
    if not sofas:
        return _na("sofa_on_longest_wall", "no sofa")
    main = max(sofas, key=lambda s: ctx.items[s].w)
    wall = back_wall(g.layout[main])
    if wall is None:
        return _soft("sofa_on_longest_wall", 1.0, [f"{_name(ctx, main)} is not on a wall"])
    pen = 1 - G.wall_length(wall, ctx.W, ctx.L) / max(ctx.W, ctx.L)
    return _soft("sofa_on_longest_wall", pen, [f"the main sofa is on the shorter {wall} wall"] if pen > EPS else [])


def table_with_sofa(g: Geo) -> RuleOutcome:
    """With seating in the room, a table belongs in front of it as the coffee table."""
    ctx = g.ctx
    tables, sofas = [i for i in _placed(g, ("table",))], _placed(g, ("sofa",))
    if not tables or not sofas:
        return _na("table_with_sofa", "no table or no sofa")
    paired = coffee_tables(g)
    lone = [t for t in tables if t not in paired]
    return _soft("table_with_sofa", float(len(lone)), [f"{_name(ctx, t)} is not in front of a sofa" for t in lone])


def desk_near_window(g: Geo) -> RuleOutcome:
    ctx = g.ctx
    desks = [i for i, s in enumerate(ctx.items) if role(s) == "desk" and g.layout[i] is not None]
    if not desks or not ctx.windows:
        return _na("desk_near_window", "no desk or no window")
    pen, det = 0.0, []
    for i in desks:
        r = g.rects[i]
        d = min(G.rect_gap(r, G.opening_square(o.wall, o.off, o.width, 1, ctx.W, ctx.L)) for o in ctx.windows)
        pen += min(max(d, 0.0) / 25, 20)
        if d > 50:
            det.append(f"{_name(ctx, i)} is {d:.0f} cm from the nearest window")
    return _soft("desk_near_window", pen, det)


def visual_balance(g: Geo) -> RuleOutcome:
    """Centre of 'visual weight' (volume) close to the room centre."""
    ctx = g.ctx
    idx = list(g.solid)
    total = sum(ctx.items[i].w * ctx.items[i].d * ctx.items[i].h for i in idx)
    if not total:
        return _na("visual_balance", "nothing placed")
    cx = sum(g.layout[i][0] * ctx.items[i].w * ctx.items[i].d * ctx.items[i].h for i in idx) / total
    cy = sum(g.layout[i][1] * ctx.items[i].w * ctx.items[i].d * ctx.items[i].h for i in idx) / total
    off = math.hypot(cx - ctx.W / 2, cy - ctx.L / 2)
    pen = off / math.hypot(ctx.W, ctx.L)
    return _soft("visual_balance", pen if off > 30 else 0.0,
                 [f"the furniture weight sits {off:.0f} cm off the room centre"] if off > 30 else [], round(off, 1))


SOFT_RULES = (main_path_90, bed_side_space_75, bed_not_under_ac, nightstands_by_bed,
              tv_no_window_glare, seating_conversation, lamp_near_seat,
              decor_against_wall, rug_under_anchor,
              bed_centred_on_wall, bed_away_from_door, sofa_on_longest_wall, table_with_sofa,
              desk_near_window, visual_balance)
SOFT_RULE_IDS = tuple(f.__name__ for f in SOFT_RULES)
assert set(SOFT_RULE_IDS) == set(SOFT_WEIGHTS), "every soft rule needs a weight in design_rules.SOFT_WEIGHTS"


def soft_penalty(g: Geo) -> float:
    return sum(SOFT_WEIGHTS[fn.__name__] * fn(g).penalty for fn in SOFT_RULES)
