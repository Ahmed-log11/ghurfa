"""
test_solver_rules.py

Owner: Person 4 (Space)
Purpose: One layout that passes and one that fails, for every design rule.
"""

from backend.tests.solver_helpers import door, item, room, window

from backend.tools.solver import guidelines as GL
from backend.tools.solver.rules import (HARD_RULE_IDS, Ctx, Geo, bed_foot_clearance_60, bed_headboard_against_wall,
                              bed_not_under_window, bed_side_access_60, check, coffee_table_distance_35_50,
                              desk_clearance_75, door_swing_clear, inside_room, layout_from_room,
                              chair_at_desk, lighting_against_wall, nightstand_beside_bed, only_nightstands_beside_bed, safety_margin_5, sofa_front_clearance_35,
                              tall_furniture_against_wall, tv_away_from_openings, tv_faces_seating,
                              tv_viewing_distance, walkway_min_60, wardrobe_front_clearance_90,
                              window_not_blocked)


def run(rule, r):
    return rule(r, layout_from_room(r))


# ---------------------------------------------------------- inside_room / overlap

def test_overlap_fails_safety_margin():
    ok = room(400, 400, [item("wardrobe", 100, 50, 200, 60, 30, 0), item("wardrobe", 100, 50, 200, 200, 30, 0)])
    bad = room(400, 400, [item("wardrobe", 100, 50, 200, 60, 30, 0), item("wardrobe", 100, 50, 200, 120, 30, 0)])
    assert run(safety_margin_5, ok).passed
    o = run(safety_margin_5, bad)
    assert not o.passed and "overlaps" in o.detail


def test_inside_room_and_flat_items():
    out = room(300, 300, [item("wardrobe", 100, 50, 200, 20, 30, 0)])
    assert not run(inside_room, out).passed
    assert run(inside_room, room(300, 300, [item("wardrobe", 100, 50, 200, 60, 30, 0)])).passed
    # a rug under a bed is fine
    rug = room(400, 400, [item("bed", 160, 200, 100, 200, 110, 0), item("rug", 200, 290, 1, 200, 150, 0)])
    assert run(safety_margin_5, rug).passed


def test_unplaced_item_fails_inside_room():
    assert not run(inside_room, room(300, 300, [item("table", 50, 50, 40)])).passed


def test_overlap_penalty_grows():
    a = room(400, 400, [item("table", 100, 100, 40, 100, 100, 0), item("table", 100, 100, 40, 195, 100, 0)])
    b = room(400, 400, [item("table", 100, 100, 40, 100, 100, 0), item("table", 100, 100, 40, 150, 100, 0)])
    assert 0 < run(safety_margin_5, a).penalty < run(safety_margin_5, b).penalty


# ------------------------------------------------------------- safety_margin_5

def test_margin_3cm_gap_fails_10cm_passes():
    gap3 = room(400, 400, [item("table", 50, 50, 40, 100, 100, 0), item("table", 50, 50, 40, 153, 100, 0)])
    gap10 = room(400, 400, [item("table", 50, 50, 40, 100, 100, 0), item("table", 50, 50, 40, 160, 100, 0)])
    o = run(safety_margin_5, gap3)
    assert not o.passed and o.measured_cm == 3.0
    assert run(safety_margin_5, gap10).passed


def test_margin_is_between_items_not_walls():
    # as in the team solver: furniture may stand flat against a wall
    flush = room(400, 400, [item("wardrobe", 100, 50, 200, 50, 25, 0), item("table", 50, 50, 40, 200, 200, 0)])
    assert run(safety_margin_5, flush).passed


# ------------------------------------------------------------ door_swing_clear

def test_item_in_door_swing_fails():
    d = [door("south", 100, 90)]
    inside = room(400, 400, [item("table", 50, 50, 40, 145, 360, 0)], d)
    clear = room(400, 400, [item("table", 50, 50, 40, 300, 360, 0)], d)
    assert not run(door_swing_clear, inside).passed
    assert run(door_swing_clear, clear).passed


def test_hinge_quarter_circle_frees_the_far_corner():
    # Table tucked in the corner of the 90x90 square farthest from the hinge.
    t = [item("table", 30, 30, 40, 175, 325, 0)]  # covers x 160..190, y 310..340 (square is x 100..190, y 310..400)
    square = room(400, 400, t, [door("south", 100, 90)])
    quarter = room(400, 400, t, [door("south", 100, 90, hinge="left")])  # left seen from inside = east end
    assert not run(door_swing_clear, square).passed
    # hinge at x=190: the table corner is 20 cm from it, inside the radius → still blocked
    assert not run(door_swing_clear, quarter).passed
    quarter_r = room(400, 400, t, [door("south", 100, 90, hinge="right")])  # hinge at x=100
    # nearest table point (160, 340) is sqrt(60^2+60^2) = 85 cm < 90 → blocked; move it to the corner
    far = [item("table", 20, 20, 40, 180, 320, 0)]  # x 170..190, y 310..330: nearest point (170, 330) → 104 cm
    assert run(door_swing_clear, room(400, 400, far, [door("south", 100, 90, hinge="right")])).passed
    assert not run(door_swing_clear, room(400, 400, far, [door("south", 100, 90)])).passed
    assert not run(door_swing_clear, quarter_r).passed


def test_out_swing_and_no_door():
    t = [item("table", 50, 50, 40, 145, 360, 0)]
    assert run(door_swing_clear, room(400, 400, t, [door("south", 100, 90, swing="out")])).passed
    assert not run(door_swing_clear, room(400, 400, t)).applies


# -------------------------------------------------------------- walkway_min_60

def _corridor(gap):
    # Wardrobe on the north wall; a wall of lamps (no use side) at y≈200 leaves one gap.
    left_w = 115
    right_x0 = 5 + left_w + gap
    items = [
        item("wardrobe", 100, 58, 200, 150, 34, 0),
        item("lighting", left_w, 40, 160, 5 + left_w / 2, 200, 0),
        item("lighting", 295 - right_x0, 40, 160, (right_x0 + 295) / 2, 200, 0),
    ]
    return room(300, 400, items, [door("south", 105, 90)])


def test_walkway_50cm_fails_70cm_passes():
    o = run(walkway_min_60, _corridor(50))
    assert not o.passed and o.penalty == 1 and "wardrobe[0]" in o.detail
    ok = run(walkway_min_60, _corridor(70))
    assert ok.passed and ok.measured_cm == 70.0


def test_walkway_blocked_doorway():
    r = room(300, 400, [item("wardrobe", 100, 58, 200, 150, 34, 0), item("lighting", 90, 40, 160, 150, 370, 0)],
             [door("south", 105, 90)])
    o = run(walkway_min_60, r)
    assert not o.passed and "doorway is blocked" in o.detail and o.penalty == 2


def test_wide_bed_needs_both_long_sides():
    # 168 cm bed pushed against the west wall: east side reachable, west side not.
    r = room(400, 400, [item("bed", 168, 212, 100, 89, 111, 0)], [door("south", 200, 90)])
    assert not run(walkway_min_60, r).passed
    r2 = room(400, 400, [item("bed", 168, 212, 100, 200, 111, 0)], [door("south", 200, 90)])
    assert run(walkway_min_60, r2).passed
    # under 120 cm wide a bed needs only one long side; from 120 (team solver) it needs both
    r3 = room(400, 400, [item("bed", 110, 200, 100, 60, 105, 0)], [door("south", 200, 90)])
    assert run(walkway_min_60, r3).passed
    r4 = room(400, 400, [item("bed", 120, 200, 100, 65, 105, 0)], [door("south", 200, 90)])
    assert not run(walkway_min_60, r4).passed


# -------------------------------------------------------- bed_not_under_window

def test_window_behind_headboard_fails():
    bad = room(400, 400, [item("bed", 160, 200, 100, 200, 105, 0)], [window("north", 150, 100)])
    ok = room(400, 400, [item("bed", 160, 200, 100, 200, 105, 0)], [window("east", 150, 100)])
    assert not run(bed_not_under_window, bad).passed
    assert run(bed_not_under_window, ok).passed


def test_headboard_away_from_wall_fails():
    far = room(400, 400, [item("bed", 160, 200, 100, 200, 130, 0)])  # headboard 30 cm off the wall
    o = run(bed_headboard_against_wall, far)
    assert not o.passed and o.measured_cm == 30.0
    assert run(bed_headboard_against_wall, room(400, 400, [item("bed", 160, 200, 100, 200, 105, 0)])).passed


def test_headboard_across_a_door_fails():
    r = room(400, 400, [item("bed", 160, 200, 100, 200, 100, 0)], [door("north", 150, 90)])
    o = run(bed_headboard_against_wall, r)
    assert not o.passed and "door" in o.detail


def test_bed_away_from_window_wall_passes_under_window_rule():
    # bed 50 cm off the window wall: no longer "under" the window (40 cm zone)
    r = room(400, 400, [item("bed", 160, 200, 100, 200, 150, 0)], [window("north", 150, 100)])
    assert run(bed_not_under_window, r).passed
    assert not run(bed_not_under_window, room(400, 400, [item("bed", 160, 200, 100, 200, 105, 0)])).applies


def test_high_sill_window_still_counts_behind_headboard():
    r = room(400, 400, [item("bed", 160, 200, 100, 200, 105, 0)], [window("north", 150, 100, sill_cm=140)])
    assert not run(bed_not_under_window, r).passed


# --------------------------------------------------------- tv_viewing_distance

def test_tv_distance():
    # 55": diagonal 139.7 cm → 140-349 cm. TV on north wall faces south; sofa on south wall faces north.
    def r(L):
        return room(400, L, [item("tv_unit", 160, 45, 55, 200, 27.5, 0, screen_in=55),
                             item("sofa", 210, 88, 82, 200, L - 49, 180)], rtype="majlis")
    ok, near = r(330), r(200)
    assert run(tv_viewing_distance, ok).passed
    o = run(tv_viewing_distance, near)
    assert not o.passed and o.measured_cm < 140


def test_tv_must_face_seat():
    r = room(400, 330, [item("tv_unit", 160, 45, 55, 200, 302.5, 180, screen_in=55),
                        item("sofa", 210, 88, 82, 200, 49, 0)], rtype="majlis")
    assert run(tv_faces_seating, r).passed  # tv on the south wall faces north; sofa on the north wall faces south
    r["items"][0].update({"y_cm": 27.5, "rotation_deg": 180})  # TV moved to face the north wall
    assert not run(tv_faces_seating, r).passed
    assert not run(tv_faces_seating, room(400, 400, [])).applies


def test_seat_must_face_tv():
    # TV faces the sofa, but the sofa faces away from it (back to the TV).
    r = room(400, 330, [item("tv_unit", 160, 45, 55, 200, 302.5, 180, screen_in=55),
                        item("sofa", 210, 88, 82, 200, 150, 180)], rtype="majlis")
    o = run(tv_faces_seating, r)
    assert not o.passed and "seat turned" in o.detail


def test_tv_away_from_window_and_door():
    tv = [item("tv_unit", 160, 45, 55, 200, 27.5, 0, screen_in=55)]  # north wall, x 120..280
    assert not run(tv_away_from_openings, room(400, 400, tv, [window("north", 250, 100)])).passed
    assert run(tv_away_from_openings, room(400, 400, tv, [window("north", 320, 60)])).passed  # 40 cm away
    assert not run(tv_away_from_openings, room(400, 400, tv, [door("north", 300, 90)])).passed  # 20 cm away
    assert run(tv_away_from_openings, room(400, 400, tv, [door("north", 0, 50)])).passed  # 70 cm away
    assert run(tv_away_from_openings, room(400, 400, tv, [window("east", 100, 100)])).passed  # other wall


# ------------------------------------------------- tall furniture and windows

def test_tall_furniture_against_wall():
    assert run(tall_furniture_against_wall, room(400, 400, [item("wardrobe", 120, 58, 200, 200, 34, 0)])).passed
    o = run(tall_furniture_against_wall, room(400, 400, [item("wardrobe", 120, 58, 200, 200, 60, 0)]))
    assert not o.passed  # back 31 cm off the wall
    low = room(400, 400, [item("wardrobe", 120, 58, 120, 200, 200, 0)])  # 120 cm tall: rule does not apply
    assert not run(tall_furniture_against_wall, low).applies


def test_window_not_blocked_by_tall_items():
    ward = [item("wardrobe", 120, 58, 200, 200, 34, 0)]
    low = [item("nightstand", 45, 40, 55, 200, 25, 0)]
    lamp = [item("lighting", 40, 40, 160, 200, 25, 0)]
    w = [window("north", 150, 100)]
    assert not run(window_not_blocked, room(400, 400, ward, w)).passed
    assert run(window_not_blocked, room(400, 400, low, w)).passed      # under the 100 cm sill
    assert run(window_not_blocked, room(400, 400, lamp, w)).passed     # lamps are allowed
    assert run(window_not_blocked, room(400, 400, ward, [window("east", 150, 100)])).passed
    mid = [item("table", 60, 60, 110, 200, 35, 0)]                     # 110 cm: blocks a 100 sill, not a 120 one
    assert not run(window_not_blocked, room(400, 400, mid, w)).passed
    assert run(window_not_blocked, room(400, 400, mid, [window("north", 150, 100, sill_cm=120)])).passed


# ------------------------------------------------------------------- bed access

def test_double_bed_needs_60_on_both_sides():
    # bed x 116..284 in a 400 room: 116 cm left, 116 right
    ok = room(400, 400, [item("bed", 168, 212, 100, 200, 106, 0)])
    assert run(bed_side_access_60, ok).passed
    tight = room(400, 400, [item("bed", 168, 212, 100, 130, 106, 0)])  # 46 cm on the west side
    assert not run(bed_side_access_60, tight).passed


def test_single_bed_needs_one_side():
    one = room(300, 400, [item("bed", 90, 200, 80, 50, 100, 0)])  # flush to the west wall, east side free
    assert run(bed_side_access_60, one).passed
    boxed = room(300, 400, [item("bed", 90, 200, 80, 50, 100, 0), item("wardrobe", 100, 55, 190, 150, 130, 90)])
    assert not run(bed_side_access_60, boxed).passed


def test_nightstand_by_headboard_is_not_blocking_bed_side():
    bed = item("bed", 168, 212, 100, 200, 106, 0)            # x 116..284, head on the north wall
    stand = item("nightstand", 45, 40, 55, 88, 20, 0)        # beside the head, within the first 50 cm
    assert run(bed_side_access_60, room(400, 400, [bed, stand])).passed


def test_bed_foot_clearance():
    bed = item("bed", 160, 200, 100, 200, 100, 0)            # foot at y=200
    assert run(bed_foot_clearance_60, room(400, 400, [bed])).passed
    assert not run(bed_foot_clearance_60, room(400, 240, [bed])).passed  # 40 cm to the south wall
    blocked = room(400, 400, [bed, item("table", 60, 60, 40, 200, 240, 0)])
    assert not run(bed_foot_clearance_60, blocked).passed


def test_nightstand_beside_bed():
    bed = item("bed", 160, 200, 100, 200, 100, 0)            # x 120..280
    ok = room(400, 400, [bed, item("nightstand", 45, 40, 55, 92, 20, 0)])     # 5 cm away, on the north wall
    far = room(400, 400, [bed, item("nightstand", 45, 40, 55, 40, 20, 0)])    # 57 cm away
    off_wall = room(400, 400, [bed, item("nightstand", 45, 40, 55, 92, 60, 0)])  # 40 cm off the wall
    assert run(nightstand_beside_bed, ok).passed
    assert not run(nightstand_beside_bed, far).passed
    assert not run(nightstand_beside_bed, off_wall).passed
    gap_12 = room(400, 400, [bed, item("nightstand", 45, 40, 55, 85.5, 20, 0)])  # 12 cm away: too far
    assert not run(nightstand_beside_bed, gap_12).passed


def test_only_nightstands_beside_bed():
    bed = item("bed", 160, 200, 100, 200, 100, 0)            # x 120..280, head on the north wall
    stand = item("nightstand", 45, 40, 55, 92, 20, 0)
    assert run(only_nightstands_beside_bed, room(400, 400, [bed, stand])).passed
    rug = item("rug", 200, 290, 1, 200, 150, 0)             # flat, under the bed: allowed
    assert run(only_nightstands_beside_bed, room(400, 400, [bed, stand, rug])).passed
    lamp = item("lighting", 40, 40, 160, 95, 20, 0)          # a lamp where the nightstand goes
    o = run(only_nightstands_beside_bed, room(400, 400, [bed, lamp]))
    assert not o.passed and "only nightstands" in o.detail
    desk = item("desk_chair", 55, 56, 85, 310, 150, 0)       # a chair 2 cm from the bed's side
    assert not run(only_nightstands_beside_bed, room(400, 400, [bed, desk])).passed
    assert run(only_nightstands_beside_bed, room(400, 400, [bed, item("desk_chair", 55, 56, 85, 370, 150, 0)])).passed


def test_lighting_against_wall_never_in_the_middle():
    corner = item("lighting", 40, 40, 160, 20, 20, 0)
    middle = item("lighting", 40, 40, 160, 200, 200, 0)
    assert run(lighting_against_wall, room(400, 400, [corner])).passed
    o = run(lighting_against_wall, room(400, 400, [middle]))
    assert not o.passed and "nearest wall" in o.detail
    assert run(lighting_against_wall, room(400, 400, [item("lighting", 40, 40, 160, 200, 33, 0)])).passed  # 13 cm
    assert not run(lighting_against_wall, room(400, 400, [item("lighting", 40, 40, 160, 200, 40, 0)])).passed


# ------------------------------------------------------------ front clearances

def test_wardrobe_needs_90cm_in_front():
    ward = item("wardrobe", 120, 58, 200, 200, 34, 0)  # north wall, front at y=63
    blocked = room(400, 400, [ward, item("table", 60, 60, 40, 200, 170, 0)])  # table starts at y=140 → 77 cm
    clear = room(400, 400, [ward, item("table", 60, 60, 40, 200, 190, 0)])    # starts at y=160 → 97 cm
    o = run(wardrobe_front_clearance_90, blocked)
    assert not o.passed and "wardrobe[0]" in o.detail
    assert run(wardrobe_front_clearance_90, clear).passed


def test_wardrobe_facing_the_wall_fails():
    assert not run(wardrobe_front_clearance_90, room(400, 400, [item("wardrobe", 120, 58, 200, 200, 34, 180)])).passed


def test_sofa_legroom_and_coffee_table():
    sofa = item("sofa", 210, 88, 82, 200, 49, 0)  # front at y=93
    at40 = room(400, 400, [sofa, item("table", 90, 60, 42, 200, 93 + 40 + 30, 0)], rtype="majlis")
    at20 = room(400, 400, [sofa, item("table", 90, 60, 42, 200, 93 + 20 + 30, 0)], rtype="majlis")
    at90 = room(400, 400, [sofa, item("table", 90, 60, 42, 200, 93 + 90 + 30, 0)], rtype="majlis")
    assert run(sofa_front_clearance_35, at40).passed and run(coffee_table_distance_35_50, at40).passed
    assert not run(sofa_front_clearance_35, at20).passed and not run(coffee_table_distance_35_50, at20).passed
    o = run(coffee_table_distance_35_50, at90)
    assert not o.passed and o.measured_cm == 90.0


def test_desk_needs_75_and_wide_desk_chair_is_a_desk():
    desk = item("desk_chair", 120, 60, 75, 200, 35, 0)        # 120 wide → desk, front at y=65
    chair = item("desk_chair", 50, 52, 85, 200, 100, 180)    # chair in front: allowed
    assert run(desk_clearance_75, room(400, 400, [desk, chair])).passed
    blocked = room(400, 400, [desk, item("wardrobe", 100, 55, 120, 200, 150, 180)])  # starts at y=122.5 → 57 cm
    assert not run(desk_clearance_75, blocked).passed
    assert not run(desk_clearance_75, room(400, 400, [chair])).applies  # a chair alone is not a desk


# ------------------------------------------------------------------ soft rules

def soft(fn, r):
    return fn(Geo(Ctx(r), layout_from_room(r)))


def test_soft_rules_are_soft_and_not_in_checks():
    from backend.tools.solver.rules import to_checks
    r = room(400, 400, [item("bed", 160, 200, 100, 200, 105, 0)], [{"kind": "ac", "wall": "north", "offset_cm": 150,
             "width_cm": 80, "confidence": 1.0, "confirmed": True}])
    o = soft(GL.bed_not_under_ac, r)
    assert o.level == "soft" and not o.passed
    assert "bed_not_under_ac" not in [c["id"] for c in to_checks(check(r))["rules"]]


def test_tv_window_glare():
    tv = [item("tv_unit", 160, 45, 55, 200, 27.5, 0, screen_in=55)]  # faces south
    assert not soft(GL.tv_no_window_glare, room(400, 400, tv, [window("south", 150, 100)])).passed
    assert soft(GL.tv_no_window_glare, room(400, 400, tv, [window("east", 150, 100)])).passed


def test_lamp_near_seat_and_bed_side_space():
    bed = item("bed", 160, 200, 100, 200, 105, 0)
    assert soft(GL.bed_side_space_75, room(400, 400, [bed])).passed  # 115 cm each side
    tight = room(300, 400, [item("bed", 160, 200, 100, 150, 105, 0)])  # 70 cm each side
    o = soft(GL.bed_side_space_75, tight)
    assert not o.passed and o.measured_cm == 70.0


def test_check_returns_every_rule():
    outs = check(room(400, 400, []))
    hard = [o.id for o in outs if o.level == "hard"]
    assert hard == list(HARD_RULE_IDS)
    # the same ids, in the same order, as the team solver's RULES; the TV rules are lab extras
    assert hard[:15] == ["inside_room", "safety_margin_5", "door_swing_clear", "walkway_min_60",
                         "window_not_blocked", "tall_furniture_against_wall", "bed_headboard_against_wall",
                         "bed_not_under_window", "bed_side_access_60", "bed_foot_clearance_60",
                         "nightstand_beside_bed", "wardrobe_front_clearance_90", "sofa_front_clearance_35",
                         "coffee_table_distance_35_50", "desk_clearance_75"]
    assert [o.id for o in outs if o.level == "soft"] == list(GL.SOFT_RULE_IDS)


def test_lamp_must_be_at_a_wall_beside_the_bed_head():
    bed = item("bed", 160, 200, 100, 200, 105, 0)  # head on the north wall, x 120..280
    by_head = room(400, 400, [bed, item("lighting", 40, 40, 160, 330, 25, 0)])
    at_foot = room(400, 400, [bed, item("lighting", 40, 40, 160, 200, 235, 0)])  # in the floor, at the foot
    assert soft(GL.lamp_near_seat, by_head).passed
    o = soft(GL.lamp_near_seat, at_foot)
    assert not o.passed and "from a wall" in o.detail



def test_designer_preferences():
    bed = item("bed", 160, 200, 100, 200, 100, 0)
    assert soft(GL.bed_centred_on_wall, room(400, 400, [bed])).passed
    assert not soft(GL.bed_centred_on_wall, room(400, 400, [item("bed", 160, 200, 100, 90, 100, 0)])).passed
    assert not soft(GL.bed_away_from_door, room(400, 400, [bed], [door("south", 150, 90)])).passed  # in line
    assert soft(GL.bed_away_from_door, room(400, 400, [bed], [door("east", 300, 90)])).passed
    sofa_short = item("sofa", 210, 88, 82, 44, 250, 270)    # on the 400 west wall of a 400x600 room... short?
    long_room = room(600, 400, [sofa_short], rtype="majlis")  # west wall is 400, longest is 600
    assert not soft(GL.sofa_on_longest_wall, long_room).passed
    lone = room(500, 400, [item("sofa", 210, 88, 82, 250, 44, 0), item("table", 60, 60, 42, 60, 340, 0)],
                rtype="majlis")
    assert not soft(GL.table_with_sofa, lone).passed


def test_chair_at_desk():
    desk = item("desk", 120, 60, 75, 200, 30, 0)            # north wall, front at y=60
    at = item("desk_chair", 55, 56, 85, 200, 95, 180)        # in the 75 cm in front of the desk, facing it
    away = item("desk_chair", 55, 56, 85, 200, 300, 0)       # across the room
    assert run(chair_at_desk, room(400, 400, [desk, at])).passed
    o = run(chair_at_desk, room(400, 400, [desk, away]))
    assert not o.passed and "front of the desk" in o.detail
    assert not run(chair_at_desk, room(400, 400, [away])).applies   # no desk: the rule does not apply
    sideways = item("desk_chair", 55, 56, 85, 200, 95, 270)
    o = run(chair_at_desk, room(400, 400, [desk, sideways]))
    assert not o.passed and "turned" in o.detail
