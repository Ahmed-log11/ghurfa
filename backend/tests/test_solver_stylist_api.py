"""
test_solver_stylist_api.py

Owner: Person 4 (Space)
Purpose: What the Stylist gets from the solver: size limits before picking, and re-checking a product.
"""

import pytest
from backend.tests.solver_helpers import door, item, room, sample_room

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
