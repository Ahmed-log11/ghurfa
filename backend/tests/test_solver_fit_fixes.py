"""
test_solver_fit_fixes.py

Owner: Person 4 (Space)
Purpose: Tests for three Solver fixes in placement.py: a piece longer than the room no longer
crashes the Solver, a fit request never asks for a size no real piece has (MIN_SIZE_CM), and a
layout already scored is not scored again (faster in tight rooms).
"""

import copy
import json
from pathlib import Path

import pytest

from backend.tools.solver import placement
from backend.tools.solver.placement import MIN_SIZE_CM, solve

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"


def room(w, l, items):
    d = json.loads(SAMPLE.read_text(encoding="utf-8"))
    d["room"]["width_cm"], d["room"]["length_cm"] = w, l
    for o in d["openings"]:
        n = w if o["wall"] in ("north", "south") else l
        o["offset_cm"] = max(0, min(o["offset_cm"], n - o["width_cm"] - 5))
    d["items"] = [{"product_id": pid, "category": cat, "x_cm": None, "y_cm": None, "rotation_deg": None,
                   "w_cm": iw, "d_cm": idp, "h_cm": 50, "price_sar": 100, "reason": "test"}
                  for pid, cat, iw, idp in items]
    d.update(checks=None, budget=None, renders=[])
    d["intake"]["keep_items"] = []
    return d


def test_a_piece_longer_than_the_room_does_not_crash():
    r = room(300, 280, [("p_0001", "bed", 160, 205), ("p_0002", "wardrobe", 400, 60)])
    res = solve(r)
    wardrobe = res["room"]["items"][1]
    assert wardrobe["x_cm"] is None and "inside_room" in res["room"]["checks"]["failed"]
    req = next(q for q in res["fit_requests"] if q.category == "wardrobe")
    assert req.max_w_cm is not None and req.max_w_cm < 300  # the room's own width, minus margins


@pytest.mark.parametrize("w, l", [(250, 250), (200, 210)])
def test_never_asks_for_a_bed_no_one_makes(w, l):
    res = solve(room(w, l, [("p_0001", "bed", 160, 205), ("p_0003", "nightstand", 50, 40)]))
    (req,) = [q for q in res["fit_requests"] if q.category == "bed"]
    assert req.max_w_cm is None and "room itself is too small" in req.message


def test_every_size_asked_for_is_a_real_one():
    rooms = [room(320, 215, [("p_0001", "bed", 160, 205), ("p_0002", "wardrobe", 150, 60),
                             ("p_0003", "nightstand", 50, 40)]),
             room(260, 400, [("p_0001", "bed", 180, 210), ("p_0002", "wardrobe", 200, 60)])]
    for r in rooms:
        for q in solve(r)["fit_requests"]:
            if q.max_w_cm is not None:
                min_w, min_d = MIN_SIZE_CM.get(q.category, (0, 0))
                assert q.max_w_cm >= min_w and q.max_d_cm >= min_d, q.message


def test_the_same_layout_is_scored_once():
    r = room(250, 250, [("p_0001", "bed", 160, 205), ("p_0002", "wardrobe", 200, 60)])
    ann = placement.Annealer(placement.Ctx(r), {}, __import__("random").Random(0))
    poses = [(100.0, 120.0, 0.0), (125.0, 215.0, 180.0)]
    assert ann.cost(poses) is ann.cost(list(poses))  # the second time comes from the cache


def test_a_room_that_fits_still_passes():
    r = json.loads(SAMPLE.read_text(encoding="utf-8"))
    assert solve(copy.deepcopy(r))["room"]["checks"]["all_rules_pass"]
