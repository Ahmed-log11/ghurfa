"""
test_solver_stylist_api.py

Owner: Person 4 (Space)
Purpose: What the Stylist gets from the solver: size limits before picking, and re-checking a product.
"""

import pytest
from backend.tests.solver_helpers import door, item, room, sample_room, window

from backend.tools.solver.stylist_api import CATEGORIES, product_fits, size_limits, try_product


def test_limits_for_every_category_before_anything_is_picked():
    lim = size_limits(sample_room())
    assert set(lim["limits"]) == set(CATEGORIES)
    # the sample room's real bed (168 x 212) fits; a 300 cm wide bed does not
    assert product_fits(lim, "bed", 168, 212)
    assert not product_fits(lim, "bed", 300, 212)


def test_limits_ignore_items_that_are_not_owned():
    r = sample_room()
    empty = dict(r, items=[])
    assert size_limits(r)["limits"] == size_limits(empty)["limits"]


def test_owned_item_in_place_shrinks_the_limits():
    wardrobe = item("wardrobe", 300, 60, 200, 160, 35, 0, pid="p_0500")  # on the north wall
    free = room(320, 320, [], [door("south", 200)])
    owned = room(320, 320, [wardrobe], [door("south", 200)], keep=["p_0500"])
    assert product_fits(size_limits(free), "wardrobe", 300, 60)
    assert not product_fits(size_limits(owned), "wardrobe", 300, 60)


def test_wall_items_cannot_be_turned_free_items_can():
    lim = size_limits(room(300, 500, [], [door("south", 100)]))
    assert not product_fits(lim, "bed", 400, 100)  # a wall item may not lie across
    assert product_fits(lim, "table", 400, 100) == product_fits(lim, "table", 100, 400)


def test_tiny_room_has_no_space_for_a_double_bed():
    lim = size_limits(room(200, 250, [], [door("south", 100)]))
    assert not product_fits(lim, "bed", 168, 212)


def test_try_product_swap_that_fits():
    r = sample_room()
    out = try_product(r, {"product_id": "p_0099", "category": "wardrobe", "w_cm": 100, "d_cm": 58,
                          "h_cm": 200, "price_sar": 900}, replace_index=3)
    assert out["fits"] and out["failed"] == []
    assert out["room"]["items"][3]["product_id"] == "p_0099"
    assert r["items"][3]["product_id"] == "p_0002"  # input untouched


def test_try_product_too_big_does_not_fit():
    # a 168 cm bed already fills this 220 cm room: no wardrobe fits beside it
    r = room(220, 300, [item("bed", 168, 212, 105)], [door("east", 100)])
    out = try_product(r, {"product_id": "p_0098", "category": "wardrobe", "w_cm": 120, "d_cm": 58,
                          "h_cm": 201, "price_sar": 900})
    assert not out["fits"] and out["failed"]


def test_try_product_refuses_owned_items_and_other_categories():
    r = sample_room()
    r["intake"]["keep_items"] = ["p_0002"]
    with pytest.raises(ValueError, match="user-owned"):
        try_product(r, {"product_id": "p_0099", "category": "wardrobe", "w_cm": 100, "d_cm": 58,
                        "h_cm": 200, "price_sar": 900}, replace_index=3)
    with pytest.raises(ValueError, match="not a sofa"):
        try_product(sample_room(), {"product_id": "p_0099", "category": "sofa", "w_cm": 100, "d_cm": 58,
                                    "h_cm": 80, "price_sar": 900}, replace_index=3)


# ---------------------------------------------------- bed limits follow the bed rules


def _bed_fits_for_real(r, w, d):
    return try_product(r, {"product_id": "x", "category": "bed", "w_cm": w, "d_cm": d,
                           "h_cm": 105, "price_sar": 1})["fits"]


def test_bed_limit_keeps_60_cm_free_at_the_foot():
    # 300 cm deep: a 250 cm long bed leaves no 60 cm at its foot, a 230 cm one does
    r = room(300, 300, [], [door("east", 200)])
    lim = size_limits(r)
    assert not product_fits(lim, "bed", 120, 250) and not _bed_fits_for_real(r, 120, 250)
    assert product_fits(lim, "bed", 120, 230) and _bed_fits_for_real(r, 120, 230)


def test_bed_limit_keeps_the_headboard_off_windows():
    # the long walls are all window except the corners: no wall is left for a headboard
    # in a room this narrow, while the same room without windows takes a single bed
    walls = [window("north", 30, 140), window("south", 30, 140)]
    plain = size_limits(room(200, 300, [], [door("east", 200)]))
    windows = size_limits(room(200, 300, [], [door("east", 200)] + walls))
    assert product_fits(plain, "bed", 90, 190)
    assert not product_fits(windows, "bed", 90, 190)


def test_bed_limit_one_free_side_is_for_single_beds_only():
    # door floor in a corner leaves one free side: a 115 cm bed fits, a 120 cm double needs both
    r = room(250, 270, [], [door("west", 100)])
    lim = size_limits(r)
    assert product_fits(lim, "bed", 115, 200) == _bed_fits_for_real(r, 115, 200)
    assert product_fits(lim, "bed", 120, 200) == _bed_fits_for_real(r, 120, 200)
