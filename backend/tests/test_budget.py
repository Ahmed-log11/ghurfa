"""
test_budget.py

Owner: Shaden (Products)
Purpose: Tests for budget, run on data/rooms/sample_room.json, the mock products,
and the mock products plus a few extra rows for swap cases.
"""

import csv
import json
from pathlib import Path

import pytest

from backend.graph.state import update_room
from backend.schemas.room import Room
from backend.tools import budget as budget_mod
from backend.tools.budget import PriceMismatchError, budget_report, room_total
from backend.tools.catalog import COLUMNS, MOCK_CATALOG, use_catalog
from backend.tools.matching import room_context
from backend.tools.registry import ToolInputError, registry

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"
# Sample room items: 0 bed p_0001 3299, 1-2 nightstand p_0003 349, 3 wardrobe p_0002 1450,
# 4 rug p_0006 1199, 5 lamp p_0007 449, 6 prayer mat p_0010 149 = 7244 SAR.


@pytest.fixture(autouse=True)
def mock_catalog():
    use_catalog(MOCK_CATALOG)
    yield
    use_catalog(None)


@pytest.fixture
def room() -> Room:
    return Room.model_validate(json.loads(SAMPLE.read_text(encoding="utf-8")))


@pytest.fixture(autouse=True)
def no_solver(monkeypatch):
    """The Solver takes seconds per call; tests that need it set their own answer."""
    def fail(*a, **k):
        raise AssertionError("Solver called unexpectedly")
    monkeypatch.setattr(budget_mod, "_solver_fits", fail)


def with_intake(room: Room, **changes) -> Room:
    return room.model_copy(update={"intake": room.intake.model_copy(update=changes)})


def near(room: Room) -> Room:
    """Budget 7,500 for the 7,244 SAR sample room: close enough for swaps to be suggested."""
    return with_intake(room, budget_sar=7500)


def row(pid, category, w, d, price, tags, **kw) -> dict:
    r = {"product_id": pid, "name": f"Test {category}", "category": category, "store": "ABYAT",
         "width_cm": w, "depth_cm": d, "height_cm": kw.pop("h", 50), "price_sar": price,
         "url": "https://www.abyat.com/", "image_file": f"{pid}.jpg", "style_tags": tags,
         "added_by": "Shaden", "verified": "TRUE", "notes": "", "room_type": "both",
         "seats": "", "image_url": ""}
    r.update(kw)
    return r


def mock_plus(tmp_path: Path, extra: list[dict]) -> None:
    """Mock catalog plus extra rows, so the sample room's items still resolve."""
    with MOCK_CATALOG.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    path = tmp_path / "products.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows + extra)
    use_catalog(path)


# ---------------------------------------------------------------------------
# Totals
# ---------------------------------------------------------------------------


def test_total_of_the_sample_room(room):
    rep = budget_report(room)
    assert rep.total_sar == 7244 == room.budget.total_sar
    assert (rep.limit_sar, rep.within_budget, rep.over_by_sar) == (15000, True, 0)
    assert rep.suggestions == []  # the mock catalog has one product per category


def test_over_budget(room):
    rep = budget_report(with_intake(room, budget_sar=5000))
    assert (rep.within_budget, rep.over_by_sar) == (False, 2244)
    assert any("over budget" in n for n in rep.notes)


def test_owned_items_cost_nothing_and_are_never_swapped(room, tmp_path):
    mock_plus(tmp_path, [row("p_3001", "bed", 160, 200, 1999, "modern_najdi", room_type="bedroom")])
    rep = budget_report(with_intake(room, keep_items=["p_0001"]))
    assert rep.total_sar == 7244 - 3299 and rep.owned_items == ["p_0001"]
    assert all(s.product_id != "p_0001" for s in rep.suggestions)


def test_price_that_differs_from_the_catalog_is_an_error(room):
    data = room.model_dump(by_alias=True)
    data["items"][4]["price_sar"] = 99  # someone (an LLM?) wrote its own price
    with pytest.raises(PriceMismatchError, match="item 4.*p_0006"):
        room_total(Room.model_validate(data))


def test_no_budget_yet(room):
    rep = budget_report(with_intake(room, budget_sar=None))
    assert rep.limit_sar is None and rep.within_budget is None and rep.to_budget() is None


def test_writes_a_valid_budget_part(room):
    rep = budget_report(with_intake(room, budget_sar=5000))
    new = update_room(room, "budget", budget=rep.to_budget())
    assert new.budget.total_sar == 7244 and new.budget.limit_sar == 5000
    assert new.items == room.items  # budget never touches the selection


# ---------------------------------------------------------------------------
# Cheaper alternatives
# ---------------------------------------------------------------------------


def test_same_style_smaller_and_cheaper_is_suggested(room, tmp_path):
    room = near(room)
    mock_plus(tmp_path, [row("p_3001", "nightstand", 40, 35, 199, "japandi")])
    (s,) = budget_report(room).suggestions
    assert (s.product_id, s.alternative_id, s.item_indexes) == ("p_0003", "p_3001", [1, 2])
    assert (s.price_sar, s.alternative_price_sar, s.saving_sar) == (349, 199, 300)
    assert s.shared_styles == ["japandi"] and s.fit == "smaller"
    assert (s.alternative_name, s.alternative_url) == ("Test nightstand", "https://www.abyat.com/")
    assert "300 SAR less for 2 items" in s.reason


@pytest.mark.parametrize("extra", [
    row("p_3001", "nightstand", 40, 35, 99, "classic_gulf"),              # other style
    row("p_3001", "nightstand", 40, 35, 399, "japandi"),                  # not cheaper
    row("p_3001", "nightstand", 40, 35, 99, "japandi", verified="FALSE"), # not checked
    row("p_3001", "nightstand", 40, 35, 99, "japandi", room_type="majlis"),
    row("p_3001", "table", 40, 35, 99, "japandi"),                        # other category
])
def test_no_suggestion_that_breaks_a_rule(room, tmp_path, extra):
    mock_plus(tmp_path, [extra])
    assert budget_report(room).suggestions == []


def test_bigger_alternative_needs_the_solver(room, tmp_path, monkeypatch):
    room = near(room)
    # Wardrobe p_0002 is 120x58 minimal;scandinavian. This one is cheaper but bigger.
    mock_plus(tmp_path, [row("p_3001", "wardrobe", 130, 60, 999, "minimal", h=200)])
    assert budget_report(room, check_fit=False).suggestions == []

    calls = []
    monkeypatch.setattr(budget_mod, "_solver_fits",
                        lambda r, alt, i: calls.append((alt.product_id, i)) or True)
    (s,) = budget_report(room).suggestions
    assert (s.alternative_id, s.fit, s.saving_sar) == ("p_3001", "solver", 451)
    assert calls == [("p_3001", 3)]  # tried in place of item 3

    monkeypatch.setattr(budget_mod, "_solver_fits", lambda r, alt, i: False)
    assert budget_report(room).suggestions == []


def test_best_taste_wins_then_biggest_saving_first(room, tmp_path):
    room = near(room)
    mock_plus(tmp_path, [
        row("p_3001", "rug", 200, 290, 599, "classic_gulf"),
        row("p_3002", "rug", 200, 290, 899, "modern_najdi"),     # nicer for this user
        row("p_3003", "lighting", 30, 30, 399, "warm_modern", h=150),
        row("p_3004", "nightstand", 40, 35, 199, "scandinavian"),
    ])
    rep = budget_report(room, max_suggestions=5)
    assert [(s.product_id, s.alternative_id) for s in rep.suggestions] == [
        ("p_0006", "p_3002"), ("p_0003", "p_3004"), ("p_0007", "p_3003")]
    assert [s.saving_sar for s in rep.suggestions] == [300, 300, 50]
    assert rep.total_if_all_applied_sar == 7244 - 650
    assert len(budget_report(room, max_suggestions=1).suggestions) == 1


def test_suggestions_fit_the_room_schema(room, tmp_path):
    room = near(room)
    mock_plus(tmp_path, [row("p_3001", "nightstand", 40, 35, 199, "japandi")])
    budget = budget_report(room).to_budget()
    assert budget.suggestions[0]["alternative_price_sar"] == 199
    Room.model_validate({**room.model_dump(by_alias=True), "budget": budget.model_dump()})


# ---------------------------------------------------------------------------
# LLM tool
# ---------------------------------------------------------------------------


def test_check_budget_tool(room):
    with room_context(room):
        out = registry.call("check_budget", {"max_suggestions": 2})
    assert out.total_sar == 7244


@pytest.mark.parametrize("args", [
    {"max_suggestions": 50}, {"max_suggestions": -1}, {"total_sar": 1},
])
def test_check_budget_rejects_bad_input(room, args):
    with room_context(room), pytest.raises(ToolInputError):
        registry.call("check_budget", args)


def test_swaps_only_when_close_to_or_over_the_budget(room, tmp_path):
    mock_plus(tmp_path, [row("p_3001", "nightstand", 40, 35, 199, "japandi")])
    roomy = budget_report(room)                      # 7,244 of 15,000
    assert roomy.suggestions == [] and "well within budget" in roomy.notes[0]
    assert len(budget_report(room, only_near_budget=False).suggestions) == 1
    assert len(budget_report(with_intake(room, budget_sar=8000)).suggestions) == 1   # 90.6%
    assert len(budget_report(with_intake(room, budget_sar=5000)).suggestions) == 1   # over
    assert budget_report(with_intake(room, budget_sar=None)).suggestions == []
