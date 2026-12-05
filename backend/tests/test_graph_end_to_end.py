"""
test_graph_end_to_end.py

Owner: Ahmed
Purpose: The mock room (data/rooms/sample_room.json) runs through the whole graph with
placeholder nodes and ends with a done event. Also covers the Solver -> Stylist loop
and the error paths.

Placeholders stand in for teammates' nodes. When a real node ships, swap it in by name:
    nodes = placeholder_nodes(sample); nodes["stylist"] = real_stylist
"""

import json
from pathlib import Path

import pytest

from backend.graph.events import DoneEvent, StepEvent, step
from backend.graph.graph import MAX_FIT_TRIES, NODE_ORDER, build_graph, run_design
from backend.graph.state import node_update
from backend.schemas.room import Checks, RuleResult, Room

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"


@pytest.fixture
def sample() -> Room:
    return Room.model_validate(json.loads(SAMPLE.read_text(encoding="utf-8")))


@pytest.fixture
def mock_room(sample) -> Room:
    """The sample room as it is before the design run: setup + openings only."""
    return sample.model_copy(
        update={"intake": None, "style_dna": None, "items": [], "checks": None, "budget": None, "renders": []}
    )


# ---------------------------------------------------------------------------
# Placeholder nodes: each writes only its own fields, taken from the sample room
# ---------------------------------------------------------------------------

PASS = Checks(all_rules_pass=True, rules=[RuleResult(id="walkway_min_60", passed=True)])
FAIL = Checks(all_rules_pass=False, failed=["walkway_min_60"], rules=[RuleResult(id="walkway_min_60", passed=False)])


def placeholder_nodes(sample: Room, fits_on_try: int | None = 2) -> dict:
    """fits_on_try: Solver run on which the layout fits (None = never)."""
    solver_runs = {"n": 0}

    def simple(name, label, **fields):
        def node(state):
            return node_update(name, state["room"], events=[step(name, label, f"{label} done.")], **fields)
        return node

    def stylist(state):
        unplaced = [i.model_copy(update={"x_cm": None, "y_cm": None, "rotation_deg": None}) for i in sample.items]
        return node_update("stylist", state["room"], events=[step("stylist", "Stylist", "Picked 7 products.")], items=unplaced)

    def solver(state):
        solver_runs["n"] += 1
        if solver_runs["n"] == fits_on_try:
            return node_update("solver", state["room"], events=[step("solver", "Solver", "Every rule passes.")],
                               items=sample.items, checks=PASS)
        return node_update("solver", state["room"],
                           events=[step("solver", "Coordinator", "The bed does not fit. Asking the Stylist for a smaller one.")],
                           checks=FAIL)

    return {
        "room_scout": simple("room_scout", "Room scout"),
        "coordinator": simple("coordinator", "Coordinator", intake=sample.intake),
        "taste": simple("taste", "Taste", style_dna=sample.style_dna),
        "stylist": stylist,
        "solver": solver,
        "budget": simple("budget", "Budget", budget=sample.budget),
        "render": simple("render", "Render", renders=sample.renders),
    }


def steps(events):
    return [e.node for e in events if isinstance(e, StepEvent)]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_mock_room_runs_end_to_end_and_ends_with_done(mock_room, sample):
    events = list(run_design(mock_room, placeholder_nodes(sample)))

    assert steps(events) == [
        "room_scout", "coordinator", "taste",
        "stylist", "solver",            # try 1: does not fit
        "stylist", "solver",            # try 2: fits
        "budget", "render",
    ]
    last = events[-1]
    assert isinstance(last, DoneEvent)
    assert (last.room_id, last.all_rules_pass) == ("room_01", True)
    assert sum(isinstance(e, DoneEvent) for e in events) == 1
    assert all(e.to_sse().startswith(f"event: {e.event}\n") for e in events)  # ready for SSE


def test_layout_that_never_fits_stops_after_max_tries(mock_room, sample):
    events = list(run_design(mock_room, placeholder_nodes(sample, fits_on_try=None)))

    nodes = steps(events)
    assert nodes.count("solver") == MAX_FIT_TRIES
    assert nodes.count("stylist") == MAX_FIT_TRIES
    assert nodes[-3:] == ["coordinator", "budget", "render"]  # Coordinator explains, flow goes on
    assert "3 tries" in events[-4].text
    assert events[-1].all_rules_pass is False


def test_node_error_gives_a_failed_step_not_a_crash(mock_room, sample):
    nodes = placeholder_nodes(sample)

    def broken_stylist(state):
        raise RuntimeError("catalog not loaded")

    nodes["stylist"] = broken_stylist
    events = list(run_design(mock_room, nodes))

    assert steps(events) == ["room_scout", "coordinator", "taste", "stylist"]  # stops at the failure
    assert "could not finish" in events[-2].text
    assert isinstance(events[-1], DoneEvent) and events[-1].all_rules_pass is False


def test_node_writing_a_field_it_does_not_own_fails_cleanly(mock_room, sample):
    nodes = placeholder_nodes(sample)

    def sneaky_taste(state):
        room = state["room"].model_copy(update={"budget": sample.budget})  # taste does not own budget
        return {"room": room, "events": [step("taste", "Taste", "Done.")]}

    nodes["taste"] = sneaky_taste
    events = list(run_design(mock_room, nodes))

    assert steps(events)[-1] == "taste"
    assert events[-1].all_rules_pass is False


def test_missing_real_nodes_fail_cleanly(mock_room, monkeypatch):
    """No nodes passed: the real ones are loaded; a node that is not built yet is skipped
    with a step event, and the run still ends with done. No API key: no real LLM calls."""
    import backend.graph.graph as graph_mod

    monkeypatch.setattr(graph_mod, "ENV_FILE", graph_mod.ENV_FILE.with_name("no-such.env"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    events = list(run_design(mock_room))
    assert isinstance(events[0], StepEvent) and events[0].node == "room_scout"
    assert isinstance(events[-1], DoneEvent)


def test_node_not_built_yet_is_skipped(sample):
    from backend.graph.graph import _not_ready

    nodes = placeholder_nodes(sample)
    nodes["render"] = _not_ready("render", "no module yet")
    events = list(run_design(sample, nodes))
    texts = [e.text for e in events if isinstance(e, StepEvent) and e.node == "render"]
    assert texts == ["Render is not ready yet, skipped."]
    assert isinstance(events[-1], DoneEvent)


def test_nodes_are_plugged_in_by_name(sample):
    nodes = placeholder_nodes(sample)
    assert set(nodes) == set(NODE_ORDER)
    with pytest.raises(ValueError, match="missing"):
        build_graph({k: v for k, v in nodes.items() if k != "render"})


def test_real_stylist_gets_the_llm_when_a_key_is_set(monkeypatch):
    """Design runs give the Stylist its Claude agent; without a key it uses the code picker."""
    import backend.graph.graph as graph_mod
    import backend.nodes.stylist_agent as agent_mod

    monkeypatch.setattr(graph_mod, "ENV_FILE", graph_mod.ENV_FILE.with_name("no-such.env"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert graph_mod.stylist_llm() is None
    assert "llm" not in getattr(graph_mod.load_nodes()["stylist"], "keywords", {})

    class FakeAgent:  # stands in for ClaudeAgent: no network, no real key
        pass

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setattr(agent_mod, "ClaudeAgent", FakeAgent)
    stylist = graph_mod.load_nodes()["stylist"]
    assert isinstance(stylist.keywords["llm"], FakeAgent)
