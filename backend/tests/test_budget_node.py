"""
test_budget_node.py

Owner: Shaden (Products)
Purpose: Tests for the Budget node (backend/nodes/budget.py) on data/rooms/sample_room.json
and the mock products. The Solver is faked: it takes seconds per call.
"""

import csv
import json
from pathlib import Path

import pytest

from backend.graph.graph import NODE_PATHS, load_nodes
from backend.graph.state import initial_state
from backend.nodes.budget import NODE, budget
from backend.schemas.room import Room
from backend.tools import budget as budget_mod
from backend.tools.catalog import COLUMNS, MOCK_CATALOG, use_catalog

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"
TOTAL = 7244  # sample room items at mock catalog prices


@pytest.fixture(autouse=True)
def mock_catalog():
    use_catalog(MOCK_CATALOG)
    yield
    use_catalog(None)


@pytest.fixture
def solver_calls(monkeypatch):
    calls = []

    def fake(room, alt, index):
        calls.append(alt.product_id)
        return True
    monkeypatch.setattr(budget_mod, "_solver_fits", fake)
    return calls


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


def sample(**intake) -> Room:
    room = Room.model_validate(json.loads(SAMPLE.read_text(encoding="utf-8")))
    return room.model_copy(update={"intake": room.intake.model_copy(update=intake)})


def texts(out) -> list[str]:
    return [e.text for e in out["events"]]


def test_graph_loads_this_node():
    assert NODE_PATHS["budget"] == "backend.nodes.budget:budget"
    assert load_nodes()["budget"] is budget


def test_within_budget_writes_total_and_does_not_call_the_solver(solver_calls):
    out = budget(initial_state(sample(budget_sar=15000)))
    b = out["room"].budget
    assert (b.total_sar, b.limit_sar) == (TOTAL, 15000)
    assert solver_calls == [] and b.suggestions == []
    assert texts(out) == ["Total 7,244 SAR of 15,000 SAR: 7,756 SAR left."]
    assert all(e.node == NODE for e in out["events"])


def test_over_budget_without_swaps(solver_calls):
    out = budget(initial_state(sample(budget_sar=6000)))
    b = out["room"].budget
    assert b.total_sar == TOTAL and b.limit_sar == 6000 and b.suggestions == []
    assert texts(out) == ["Total 7,244 SAR: 1,244 SAR over your 6,000 SAR budget.",
                          "No cheaper same-style swaps in the catalog for these pieces."]


def test_over_budget_checks_bigger_swaps_with_the_solver(solver_calls, tmp_path):
    mock_plus(tmp_path, [
        row("p_3001", "nightstand", 40, 35, 199, "japandi"),              # smaller: no Solver
        row("p_3002", "wardrobe", 130, 60, 999, "minimal", h=200),        # bigger: Solver
    ])
    out = budget(initial_state(sample(budget_sar=6000)))
    found = {s["alternative_id"]: s["fit"] for s in out["room"].budget.suggestions}
    assert found == {"p_3001": "smaller", "p_3002": "solver"}
    assert solver_calls == ["p_3002"]
    assert texts(out)[1].startswith("Found 2 cheaper same-style swaps, saving up to ")


SWAPS = [row("p_3001", "nightstand", 40, 35, 199, "japandi"),          # smaller: no Solver
         row("p_3002", "wardrobe", 130, 60, 999, "minimal", h=200)]      # bigger: Solver


def test_well_within_budget_suggests_no_swaps(solver_calls, tmp_path):
    mock_plus(tmp_path, SWAPS)
    out = budget(initial_state(sample(budget_sar=15000)))
    assert out["room"].budget.suggestions == [] and solver_calls == []


def test_close_to_budget_offers_only_smaller_swaps(solver_calls, tmp_path):
    mock_plus(tmp_path, SWAPS)
    out = budget(initial_state(sample(budget_sar=7500)))  # 7,244 of 7,500: within, but close
    assert [s["alternative_id"] for s in out["room"].budget.suggestions] == ["p_3001"]
    assert solver_calls == []


def test_no_budget_suggests_no_swaps(solver_calls, tmp_path):
    mock_plus(tmp_path, SWAPS)
    out = budget(initial_state(sample(budget_sar=None)))
    assert out["room"].budget is None and solver_calls == []


def test_no_budget_writes_none():
    out = budget(initial_state(sample(budget_sar=None)))
    assert out["room"].budget is None
    assert texts(out)[0] == "Total 7,244 SAR. No budget set yet."


def test_only_budget_changes():
    room = sample(budget_sar=6000)
    out = budget(initial_state(room))
    after = out["room"]
    for field in Room.model_fields:
        if field != "budget":
            assert getattr(after, field) == getattr(room, field), field


def test_no_items():
    room = sample().model_copy(update={"items": []})
    out = budget(initial_state(room))
    assert out["room"] == room
    assert texts(out) == ["No pieces picked yet, nothing to price."]


def test_price_mismatch_does_not_stop_the_design():
    room = sample()
    bad = room.items[0].model_copy(update={"price_sar": room.items[0].price_sar + 1})
    room = room.model_copy(update={"items": [bad, *room.items[1:]]})
    out = budget(initial_state(room))
    assert out["room"] == room
    assert "does not match the catalog" in texts(out)[0]


def test_step_texts_fit_the_limit():
    for limit in (None, 100, 6000, 15000):
        out = budget(initial_state(sample(budget_sar=limit)))
        assert all(len(t) <= 140 for t in texts(out))
