"""Every design rule and its numbers, in one place. Edit here, then re-run the tests.

HARD rules decide `checks.all_rules_pass`: a layout that breaks one is not usable.
SOFT rules are good practice: the solver tries to meet them, and they are reported
in the outcomes, but they never appear in `checks`.

The hard rules and their numbers are the team solver's (backend/tools/solver/rules.py), so
`checks` means the same thing in both. The TV rules are lab extras: they only apply
when a room has a tv_unit, a category the team catalogue does not have yet.

Owner: Person 4 (Space)
"""
from __future__ import annotations

# ------------------------------------------------------------------ hard: safety and use
# Same rules and numbers as the team solver (backend/tools/solver/rules.py): Neufert,
# the NKBA planning guidelines and common designer practice.
MARGIN_CM = 5.0              # gap between any two solid items
BODY_CM = 60.0               # narrowest path a person can walk through (walkway_min_60)
GRID_CM = 5.0                # walkway grid step
AGAINST_WALL_MAX_GAP_CM = 10.0  # "against the wall" allows skirting boards and cables
HEADBOARD_MAX_GAP_CM = AGAINST_WALL_MAX_GAP_CM
BED_SIDE_MIN_CM = 60.0       # free beside the bed, from 50 cm after the headboard to the foot
BED_SIDE_SKIP_HEAD_CM = 50.0  # ...the first 50 cm next to the headboard is for nightstands
BED_FOOT_MIN_CM = 60.0       # free at the foot of the bed
DOUBLE_BED_MIN_W_CM = 120.0  # from this width the bed needs both sides free
NIGHTSTAND_MAX_GAP_CM = 10.0  # nightstand next to the bed head, in line with the headboard, close
BED_SIDE_ZONE_CM = 50.0      # strip along each side of the bed where only nightstands may stand
LIGHTING_WALL_MAX_GAP_CM = 15.0  # a floor lamp stands against a wall, never out in the room
TALL_FURNITURE_MIN_H_CM = 150.0  # wardrobes / decor this tall stand against a wall
# Table lamps and small decor stand ON a surface (a nightstand first), not on the floor.
# A piece at most this tall is a tabletop piece; taller ones stay on the floor. Lamps up to 100 cm go on
# the nightstand (big table lamps too); only real floor lamps, taller than that, stand on the floor.
TABLETOP_CATS = ("lighting", "decor")
TABLETOP_MAX_H_CM = {"lighting": 100.0, "decor": 60.0}
SURFACE_CATS = ("nightstand", "desk", "tv_unit", "table")   # where tabletop pieces go, in this order
# The bed stands in the middle of its headboard wall when the room allows it (its nightstands and the
# rug under it move with it). Off by at most this much counts as the middle.
BED_CENTRE_TOLERANCE_CM = 2.0
TALL_FURNITURE_MIN_W_CM = 40.0
WINDOW_SILL_CM = 100.0       # default sill: anything taller may not stand in front of a window
WINDOW_ZONE_DEPTH_CM = 40.0  # ...within this distance of the window
COFFEE_TABLE_GAP_CM = (35.0, 50.0)  # coffee table to sofa front
COFFEE_TABLE_REACH_CM = 120.0  # a table this close in front of a sofa is its coffee table
SOFA_FRONT_INSET_CM = 10.0   # sofa legroom strip leaves 10 cm free at each arm
DESK_MIN_W_CM = 80.0         # a desk_chair item this wide is a desk, narrower is a chair

# Clear floor needed in front of an item, across its full width, to use it.
FRONT_CLEARANCE_CM = {
    "wardrobe": 90.0,  # doors and drawers open with you standing in front
    "desk": 75.0,      # room to pull the chair out and sit
    "sofa": 35.0,      # leg room; the coffee table goes at 35-50 cm
    "bench": 35.0,     # lab extra, same as a sofa
}

# TV
TV_MIN_DIAG_RATIO = 1.0      # viewing distance between 1.0x and 2.5x the screen diagonal
TV_MAX_DIAG_RATIO = 2.5
TV_MAX_OFF_AXIS_DEG = 30.0   # the screen points at the seat within this angle
SEAT_MAX_OFF_AXIS_DEG = 45.0  # the seat faces the screen within this angle
TV_WINDOW_GAP_CM = 30.0      # TV not in front of a window on its wall (plus this margin)
TV_DOOR_GAP_CM = 60.0        # TV kept this far from a door on its wall

# --------------------------------------------------------------- soft: good practice
MAIN_PATH_CM = 90.0          # comfortable main path from the door to the bed / seating
BED_SIDE_COMFORT_CM = 75.0   # comfortable space beside the bed (60 is the hard minimum)
SEATING_MAX_SPAN_CM = 300.0  # majlis sofas grouped close enough to talk (team solver: 300)
LAMP_NEAR_SEAT_CM = 60.0     # floor lamp within this distance of the bed head or a sofa end
LAMP_WALL_GAP_CM = 15.0      # ...and against a wall
RUG_ANCHOR_TOL_CM = 30.0     # rug centred under the bed / seating within this distance
NIGHTSTAND_TOL_CM = 10.0     # nightstand beside the bed head within this distance
DECOR_WALL_GAP_CM = 15.0     # decor stands against a wall

# Weight of each soft rule in the search (hard rules weigh 1000 per unit).
SOFT_WEIGHTS = {
    "main_path_90": 40.0,
    "bed_side_space_75": 2.0,
    "bed_not_under_ac": 40.0,
    "nightstands_by_bed": 1.0,
    "tv_no_window_glare": 40.0,
    "seating_conversation": 1.0,
    "lamp_near_seat": 1.0,
    "rug_under_anchor": 0.5,
    "decor_against_wall": 0.3,
    # designer preferences from the team solver (placement.soft_penalty there)
    "bed_centred_on_wall": 30.0,     # penalty = off-centre share of the wall (0-0.5)
    "bed_away_from_door": 1.0,       # 20 if the door is on the headboard wall, 15 if in line with it
    "sofa_on_longest_wall": 10.0,    # penalty = 1 - wall length / longest wall
    "table_with_sofa": 25.0,         # per table not in front of a sofa, when there is one
    "desk_near_window": 1.0,         # cm to the nearest window / 25, at most 20
    "visual_balance": 40.0,          # centre of visual weight off the room centre, share of the diagonal
}
