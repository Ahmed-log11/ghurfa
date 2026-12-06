"""
test_budget_taste_nodes.py

Owner: Ahmed
Purpose: The budget and taste graph nodes added during integration.
"""

import json
from pathlib import Path

import pytest

from backend.graph.state import initial_state
from backend.nodes.budget import budget
from backend.nodes.taste import taste
from backend.schemas.room import Room, StyleDNA
from backend.tools.catalog import MOCK_CATALOG, use_catalog

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"


@pytest.fixture
def room() -> Room:
    return Room.model_validate(json.loads(SAMPLE.read_text(encoding="utf-8")))


@pytest.fixture(autouse=True)
def mock_catalog():
    use_catalog(MOCK_CATALOG)
    yield
    use_catalog(None)


def test_budget_node_writes_budget_from_the_catalog(room):
    out = budget(initial_state(room))
    assert out["room"].budget is not None
    assert out["room"].budget.limit_sar == room.intake.budget_sar
    assert out["events"][0].node == "budget"
    # only `budget` may change
    assert out["room"].model_dump(exclude={"budget"}) == room.model_dump(exclude={"budget"})


def test_budget_node_with_no_items(room):
    empty = room.model_copy(update={"items": [], "checks": None, "budget": None})
    out = budget(initial_state(empty))
    assert out["room"] is empty and "nothing to price" in out["events"][0].text


def test_taste_node_reports_and_changes_nothing(room):
    out = taste(initial_state(room))
    assert out["room"] is room
    assert "Modern Najdi" in out["events"][0].text


def test_taste_node_without_style_dna(room):
    out = taste(initial_state(room.model_copy(update={"style_dna": None})))
    assert "neutral" in out["events"][0].text
