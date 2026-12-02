"""
test_state.py

Owner: Ahmed
Purpose: Field ownership and validation in graph/state.py.
"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.graph.events import step
from backend.graph.state import OwnershipError, node_update, update_room
from backend.schemas.room import Budget, Room

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"


@pytest.fixture
def room() -> Room:
    return Room.model_validate(json.loads(SAMPLE.read_text(encoding="utf-8")))


def test_owner_can_write(room):
    new = update_room(room, "budget", budget=Budget(total_sar=100, limit_sar=15000))
    assert new.budget.total_sar == 100
    assert room.budget.total_sar != 100  # original untouched


def test_non_owner_is_blocked(room):
    with pytest.raises(OwnershipError):
        update_room(room, "stylist", budget=Budget(total_sar=1, limit_sar=2))


def test_unknown_node_and_unknown_field(room):
    with pytest.raises(OwnershipError):
        update_room(room, "nobody", budget=None)
    with pytest.raises(OwnershipError):
        update_room(room, "budget", total=5)


def test_update_is_validated_against_the_full_room(room):
    item = room.items[0].model_copy(update={"x_cm": 5000})  # outside the room
    with pytest.raises(ValidationError):
        update_room(room, "solver", items=[item, *room.items[1:]])


def test_node_update_needs_its_own_step_event(room):
    with pytest.raises(ValueError):
        node_update("budget", room, events=[])
    with pytest.raises(ValueError):
        node_update("budget", room, events=[step("solver", "Coordinator", "hi")])
    out = node_update("budget", room, events=[step("budget", "Budget", "Total checked.")])
    assert out["room"] is room and len(out["events"]) == 1
