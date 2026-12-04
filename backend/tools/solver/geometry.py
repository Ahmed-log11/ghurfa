"""Plain geometry helpers. Units are cm; the origin is the north-west corner.

x runs west -> east, y runs north -> south. A compass bearing b (0 = north,
clockwise) points along (sin b, -cos b) in room coordinates.

Owner: Person 4 (Space)
"""
from __future__ import annotations

import math
from typing import Iterable, Optional, Sequence

EPS = 1e-6
WALLS = ("north", "east", "south", "west")
# Rotation that puts a piece of furniture with its back on that wall.
WALL_ROT = {"north": 0.0, "east": 90.0, "south": 180.0, "west": 270.0}
# Side of the axis-aligned footprint that the furniture front faces, per rotation.
FRONT_SIDE = {0: "S", 90: "W", 180: "N", 270: "E"}
BACK_WALL = {0: "north", 90: "east", 180: "south", 270: "west"}

Rect = tuple[float, float, float, float]  # x0, y0, x1, y1


def footprint(w: float, d: float, rotation_deg: Optional[float]) -> tuple[float, float]:
    rad = math.radians(rotation_deg or 0)
    c, s = abs(math.cos(rad)), abs(math.sin(rad))
    return w * c + d * s, w * s + d * c


def bearing_vec(b: float) -> tuple[float, float]:
    r = math.radians(b)
    return (math.sin(r), -math.cos(r))


def angle_diff(a: float, b: float) -> float:
    d = abs((a - b) % 360.0)
    return min(d, 360.0 - d)


def cardinal(rot: float) -> Optional[int]:
    for c in (0, 90, 180, 270):
        if angle_diff(rot, c) < 1e-6:
            return c
    return None


def wall_length(wall: str, W: float, L: float) -> float:
    return W if wall in ("north", "south") else L


def rect_of(x: float, y: float, fx: float, fy: float) -> Rect:
    return (x - fx / 2, y - fy / 2, x + fx / 2, y + fy / 2)


def overlap_area(a: Rect, b: Rect) -> float:
    ox = min(a[2], b[2]) - max(a[0], b[0])
    oy = min(a[3], b[3]) - max(a[1], b[1])
    return ox * oy if ox > EPS and oy > EPS else 0.0


def intersect(a: Rect, b: Rect) -> Optional[Rect]:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    if x1 - x0 > EPS and y1 - y0 > EPS:
        return (x0, y0, x1, y1)
    return None


def rect_gap(a: Rect, b: Rect) -> float:
    """Distance between two rectangles; negative = overlap depth."""
    dx = max(b[0] - a[2], a[0] - b[2])
    dy = max(b[1] - a[3], a[1] - b[3])
    if dx > 0 and dy > 0:
        return math.hypot(dx, dy)
    return max(dx, dy)


def inflate(r: Rect, m: float) -> Rect:
    return (r[0] - m, r[1] - m, r[2] + m, r[3] + m)


def rect_wall_dist(r: Rect, wall: str, W: float, L: float) -> float:
    return {"north": r[1], "south": L - r[3], "west": r[0], "east": W - r[2]}[wall]


def rect_wall_extent(r: Rect, wall: str) -> tuple[float, float]:
    return (r[0], r[2]) if wall in ("north", "south") else (r[1], r[3])


def span_overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def wall_band(wall: str, depth: float, W: float, L: float) -> Rect:
    """The strip of floor along a wall, `depth` deep."""
    return {
        "north": (0.0, 0.0, W, depth),
        "south": (0.0, L - depth, W, L),
        "west": (0.0, 0.0, depth, L),
        "east": (W - depth, 0.0, W, L),
    }[wall]


def opening_square(wall: str, off: float, width: float, depth: float, W: float, L: float) -> Rect:
    """Square-ish zone inside the room in front of an opening."""
    return {
        "north": (off, 0.0, off + width, depth),
        "south": (off, L - depth, off + width, L),
        "west": (0.0, off, depth, off + width),
        "east": (W - depth, off, W, off + width),
    }[wall]


class DoorZone:
    """Floor swept by a door leaf. 'square' = full w x w square, 'quarter' = quarter disc."""

    __slots__ = ("kind", "square", "center", "radius", "opening_index")

    def __init__(self, kind, square, center, radius, opening_index):
        self.kind, self.square, self.center, self.radius = kind, square, center, radius
        self.opening_index = opening_index

    @property
    def area(self) -> float:
        return self.radius ** 2 if self.kind == "square" else math.pi * self.radius ** 2 / 4

    def penetration(self, r: Rect) -> float:
        """0 when the rectangle is clear of the zone, else a positive depth (cm)."""
        clip = intersect(r, self.square)
        if clip is None:
            return 0.0
        if self.kind == "square":
            return min(clip[2] - clip[0], clip[3] - clip[1])
        cx, cy = self.center
        px = min(max(cx, clip[0]), clip[2])
        py = min(max(cy, clip[1]), clip[3])
        pen = self.radius - math.hypot(px - cx, py - cy)
        return pen if pen > EPS else 0.0


def door_zone(wall, off, width, hinge, swing, W, L, opening_index=0) -> Optional[DoorZone]:
    if swing == "out":
        return None
    sq = opening_square(wall, off, width, width, W, L)
    if hinge not in ("left", "right"):
        return DoorZone("square", sq, None, width, opening_index)
    # Hinge side seen from inside the room, looking at the wall.
    left_low = {"north": True, "east": True, "south": False, "west": False}[wall]
    low = (hinge == "left") == left_low
    a = off if low else off + width
    center = {
        "north": (a, 0.0), "south": (a, L), "west": (0.0, a), "east": (W, a),
    }[wall]
    return DoorZone("quarter", sq, center, width, opening_index)


def obb_aabb_penetration(center, half_u, half_v, u, v, r: Rect) -> float:
    """Separating-axis test between an oriented box and an axis-aligned rect.

    Returns the smallest overlap along the tested axes: <= 0 means they do not touch.
    """
    rcx, rcy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
    hx, hy = (r[2] - r[0]) / 2, (r[3] - r[1]) / 2
    dx, dy = center[0] - rcx, center[1] - rcy
    best = math.inf
    for ax in ((1.0, 0.0), (0.0, 1.0), u, v):
        ro = half_u * abs(u[0] * ax[0] + u[1] * ax[1]) + half_v * abs(v[0] * ax[0] + v[1] * ax[1])
        rr = hx * abs(ax[0]) + hy * abs(ax[1])
        ov = ro + rr - abs(dx * ax[0] + dy * ax[1])
        if ov < best:
            best = ov
    return best


def obb_corners(center, half_u, half_v, u, v):
    cx, cy = center
    return [
        (cx + su * half_u * u[0] + sv * half_v * v[0], cy + su * half_u * u[1] + sv * half_v * v[1])
        for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ]


# --------------------------------------------------------------------------- walkway grid


class WalkGrid:
    """Where a square body of side `body` can stand, on a `step` grid of body centres.

    Each grid row is stored as runs of free cells, so the flood fill works on runs
    (a few hundred) instead of cells (thousands).
    """

    def __init__(self, W: float, L: float, solids: Iterable[Rect], body: float = 60.0, step: float = 5.0):
        self.W, self.L, self.body, self.step = W, L, body, step
        half = body / 2
        self.i_lo = math.ceil(half / step - EPS)
        self.i_hi = math.floor((W - half) / step + EPS)
        self.j_lo = math.ceil(half / step - EPS)
        self.j_hi = math.floor((L - half) / step + EPS)
        blocks = []
        for r in solids:
            bi0 = math.floor((r[0] - half) / step + EPS) + 1
            bi1 = math.ceil((r[2] + half) / step - EPS) - 1
            bj0 = math.floor((r[1] - half) / step + EPS) + 1
            bj1 = math.ceil((r[3] + half) / step - EPS) - 1
            if bi0 <= bi1 and bj0 <= bj1:
                blocks.append((bj0, bj1, bi0, bi1))
        rows: list[list[tuple[int, int]]] = []
        i_lo, i_hi = self.i_lo, self.i_hi
        for j in range(self.j_lo, self.j_hi + 1):
            cuts = sorted((b[2], b[3]) for b in blocks if b[0] <= j <= b[1])
            runs = []
            cur = i_lo
            for a, b in cuts:
                if a > i_hi:
                    break
                if a > cur:
                    runs.append((cur, a - 1))
                if b + 1 > cur:
                    cur = b + 1
                if cur > i_hi:
                    break
            if cur <= i_hi:
                runs.append((cur, i_hi))
            rows.append(runs)
        self.rows = rows

    @property
    def empty(self) -> bool:
        return self.i_lo > self.i_hi or self.j_lo > self.j_hi

    def box(self, x0: float, x1: float, y0: float, y1: float):
        """Grid-index box of body centres inside a real-coordinate box, clipped to the grid."""
        s = self.step
        i0, i1 = math.ceil(x0 / s - EPS), math.floor(x1 / s + EPS)
        if i0 > i1:
            i0 = i1 = round((x0 + x1) / 2 / s)
        j0, j1 = math.ceil(y0 / s - EPS), math.floor(y1 / s + EPS)
        if j0 > j1:
            j0 = j1 = round((y0 + y1) / 2 / s)
        i0, i1 = max(i0, self.i_lo), min(i1, self.i_hi)
        j0, j1 = max(j0, self.j_lo), min(j1, self.j_hi)
        if i0 > i1 or j0 > j1:
            return None
        return (i0, i1, j0 - self.j_lo, j1 - self.j_lo)

    def _runs_in(self, box):
        i0, i1, r0, r1 = box
        for rr in range(r0, r1 + 1):
            for k, (a, b) in enumerate(self.rows[rr]):
                if a <= i1 and b >= i0:
                    yield (rr, k)

    def reach(self, boxes) -> set:
        seen = set()
        stack = []
        for bx in boxes:
            if bx is None:
                continue
            for node in self._runs_in(bx):
                if node not in seen:
                    seen.add(node)
                    stack.append(node)
        rows = self.rows
        n = len(rows)
        while stack:
            rr, k = stack.pop()
            a, b = rows[rr][k]
            for nr in (rr - 1, rr + 1):
                if 0 <= nr < n:
                    for k2, (c, d) in enumerate(rows[nr]):
                        if c <= b and d >= a and (nr, k2) not in seen:
                            seen.add((nr, k2))
                            stack.append((nr, k2))
        return seen

    def box_reached(self, reached: set, box) -> bool:
        if box is None:
            return False
        return any(node in reached for node in self._runs_in(box))


def entry_box(wall: str, off: float, width: float, half: float, W: float, L: float):
    """Real-coordinate box of body centres standing just inside a door."""
    if width >= 2 * half:
        a0, a1 = off + half, off + width - half
    else:
        a0 = a1 = off + width / 2
    if wall == "north":
        return (a0, a1, half, half + 10)
    if wall == "south":
        return (a0, a1, L - half - 10, L - half)
    if wall == "west":
        return (half, half + 10, a0, a1)
    return (W - half - 10, W - half, a0, a1)


def side_box(r: Rect, side: str, half: float, reach: float = 10.0):
    """Real-coordinate box of body centres standing at one side of a footprint."""
    x0, y0, x1, y1 = r
    if side == "S":
        return (x0, x1, y1 + half, y1 + half + reach)
    if side == "N":
        return (x0, x1, y0 - half - reach, y0 - half)
    if side == "E":
        return (x1 + half, x1 + half + reach, y0, y1)
    return (x0 - half - reach, x0 - half, y0, y1)


def free_runs(lo: float, hi: float, blocked: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """Free sub-intervals of [lo, hi] once the blocked intervals are removed."""
    out, cur = [], lo
    for a, b in sorted(blocked):
        if a > cur:
            out.append((cur, min(a, hi)))
        cur = max(cur, b)
        if cur >= hi:
            break
    if cur < hi:
        out.append((cur, hi))
    return [(a, b) for a, b in out if b - a > EPS]
