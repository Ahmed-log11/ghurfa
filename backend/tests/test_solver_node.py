"""
test_solver_node.py

Owner: Person 4 (Space)
Purpose: Tests for the Solver node, run on data/rooms/sample_room.json and small hand-made rooms.
"""

import json
from pathlib import Path

import pytest

from backend.graph.events import STEP_TEXT_MAX, StepEvent
from backend.graph.state import initial_state
from backend.nodes.solver import LABEL, NODE, solver
from backend.schemas.room import Room
from backend.tests.solver_helpers import door, item, room as make_room

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"
SIZE = ("product_id", "category", "w_cm", "d_cm", "h_cm", "price_sar")


@pytest.fixture
def room() -> Room:
    return Room.model_validate(json.loads(SAMPLE.read_text(encoding="utf-8")))


def _unplaced(r: Room) -> Room:
    items = [i.model_copy(update={"x_cm": None, "y_cm": None, "rotation_deg": None}) for i in r.items]
    return r.model_copy(update={"items": items, "checks": None})


def test_places_every_item_and_every_rule_passes(room):
    out = solver(initial_state(_unplaced(room)))
    new = out["room"]
    assert new.checks.all_rules_pass and new.checks.failed == []
    assert all(i.x_cm is not None and i.y_cm is not None and i.rotation_deg is not None for i in new.items)
    (event,) = out["events"]
    assert isinstance(event, StepEvent)
    assert (event.node, event.label) == (NODE, LABEL)
    assert "all" in event.text and len(event.text) <= STEP_TEXT_MAX


def test_writes_only_positions_and_checks(room):
    start = _unplaced(room)
    new = solver(initial_state(start))["room"]
    assert new.model_dump(exclude={"items", "checks"}) == start.model_dump(exclude={"items", "checks"})
    # same pieces, same order, real catalogue sizes and prices untouched
    assert [[getattr(i, k) for k in SIZE] for i in new.items] == [[getattr(i, k) for k in SIZE] for i in start.items]


def test_input_room_is_not_mutated(room):
    start = _unplaced(room)
    before = start.model_dump()
    solver(initial_state(start))
    assert start.model_dump() == before


def test_no_items_skips_with_an_event(room):
    empty = room.model_copy(update={"items": [], "checks": None})
    out = solver(initial_state(empty))
    assert out["room"] is empty
    assert "No furniture" in out["events"][0].text


def test_owned_item_stays_where_it_is(room):
    start = _unplaced(room)
    bed = start.items[0].model_copy(update={"x_cm": 200.0, "y_cm": 111.0, "rotation_deg": 0.0})
    items = [bed] + start.items[1:]
    intake = start.intake.model_copy(update={"keep_items": [bed.product_id]})
    start = start.model_copy(update={"items": items, "intake": intake})
    new = solver(initial_state(start))["room"]
    assert (new.items[0].x_cm, new.items[0].y_cm, new.items[0].rotation_deg) == (200.0, 111.0, 0.0)


def test_piece_that_does_not_fit_is_reported_not_resized(room):
    # 200 cm wardrobe + 168 cm double bed in a 220 x 300 room: no layout passes every rule
    small = make_room(220, 300, [item("wardrobe", 200, 60, 200, pid="p_9001", price=1800),
                                 item("bed", 168, 212, 105, pid="p_9002", price=3299)], [door("east", 100)])
    data = room.model_dump(by_alias=True)
    data["room"].update(small["room"])
    data.update(openings=small["openings"], items=small["items"], checks=None)
    tight = Room.model_validate(data)
    out = solver(initial_state(tight))
    new = out["room"]
    assert not new.checks.all_rules_pass and new.checks.failed
    texts = [e.text for e in out["events"]]
    asks = [e for e in out["events"] if e.label == "Coordinator"]  # the Coordinator asks the Stylist
    assert asks and all("Stylist" in e.text for e in asks)
    assert all(len(t) <= STEP_TEXT_MAX and e.node == NODE for t, e in zip(texts, out["events"]))
    assert [(i.w_cm, i.d_cm) for i in new.items] == [(200, 60), (168, 212)]


def test_runs_inside_a_langgraph_graph(room):
    pytest.importorskip("langgraph")
    from langgraph.graph import END, START, StateGraph

    from backend.graph.state import GraphState

    g = StateGraph(GraphState)
    g.add_node(NODE, solver)
    g.add_edge(START, NODE)
    g.add_edge(NODE, END)
    final = g.compile().invoke(initial_state(_unplaced(room)))

    assert isinstance(final["room"], Room)
    assert final["room"].checks.all_rules_pass
    assert [e.node for e in final["events"]] == [NODE]


def test_fit_requests_go_to_the_stylist(room):
    # the graph state carries fit_requests (Solver -> Stylist): filled when a piece does not fit
    small = make_room(220, 300, [item("wardrobe", 200, 60, 200, pid="p_9001", price=1800),
                                 item("bed", 168, 212, 105, pid="p_9002", price=3299)], [door("east", 100)])
    data = room.model_dump(by_alias=True)
    data["room"].update(small["room"])
    data.update(openings=small["openings"], items=small["items"], checks=None)
    tight = Room.model_validate(data)
    reqs = solver({**initial_state(tight), "fit_requests": []})["fit_requests"]
    assert reqs
    for r in reqs:
        assert {"item_index", "category", "max_w_cm", "max_d_cm"} <= set(r)
        assert r["category"] == tight.items[r["item_index"]].category

    # everything fits: the list is cleared
    assert solver({**initial_state(_unplaced(room)), "fit_requests": [reqs[0]]})["fit_requests"] == []
    # a graph state without the key gets none back
    assert solver(initial_state(_unplaced(room))).get("fit_requests", []) == []


def test_the_same_pieces_again_are_not_searched_or_asked_again(room, monkeypatch):
    """The Stylist found nothing smaller: the graph comes back with the same pieces. The Solver
    reuses its layout, the Coordinator says once that it is kept, and nothing is repeated."""
    from backend.nodes import solver as node

    small = make_room(220, 300, [item("wardrobe", 200, 60, 200, pid="p_9001", price=1800),
                                 item("bed", 168, 212, 105, pid="p_9002", price=3299)], [door("east", 100)])
    data = room.model_dump(by_alias=True)
    data["room"].update(small["room"])
    data.update(openings=small["openings"], items=small["items"], checks=None)
    tight = Room.model_validate(data)
    node._cache.clear()
    runs = []
    real = node._best_layout
    monkeypatch.setattr(node, "_best_layout", lambda r: runs.append(1) or real(r))

    state = {**initial_state(tight), "fit_requests": []}
    first = solver(state)
    asked = [e.text for e in first["events"] if e.label == "Coordinator"]
    # the Stylist answered "nothing smaller": same pieces, already placed
    state = {**state, "room": first["room"], "events": first["events"], "fit_requests": []}
    second = solver(state)
    state = {**state, "room": second["room"], "events": state["events"] + second["events"]}
    third = solver(state)

    assert len(runs) == 1                                         # searched once, not three times
    assert [e.text for e in second["events"]] == [node.KEPT]      # said once...
    assert [e.text for e in third["events"]] == [node.SAME]       # ...then not again
    assert not any(t in asked for e in second["events"] + third["events"] for t in [e.text])
    assert second["fit_requests"] == third["fit_requests"] == first["fit_requests"]
    assert second["room"].items == first["room"].items and second["room"].checks == first["room"].checks


def test_new_pieces_are_searched_again(room, monkeypatch):
    """A swap by the Stylist (a new piece, unplaced) is a new layout to search."""
    from backend.nodes import solver as node

    node._cache.clear()
    runs = []
    real = node._best_layout
    monkeypatch.setattr(node, "_best_layout", lambda r: runs.append(1) or real(r))
    state = initial_state(_unplaced(room))
    first = solver(state)
    items = list(first["room"].items)
    lamp = next(k for k, i in enumerate(items) if i.category == "lighting")
    items[lamp] = items[lamp].model_copy(update={"product_id": "p_0999", "x_cm": None, "y_cm": None,
                                                 "rotation_deg": None})
    swapped = first["room"].model_copy(update={"items": items, "checks": None})
    solver({**state, "room": swapped, "events": first["events"]})
    assert len(runs) == 2
