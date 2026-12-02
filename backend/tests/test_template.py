"""
test_template.py

Owner: Ahmed
Purpose: Tests for the example node. Copy this file to test your own node on the mock room.
"""

import json
from pathlib import Path

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from backend.graph.events import StepEvent
from backend.graph.state import initial_state
from backend.nodes._template import LABEL, NODE, template_example
from backend.schemas.room import Room

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"


@pytest.fixture
def room() -> Room:
    return Room.model_validate(json.loads(SAMPLE.read_text(encoding="utf-8")))


def test_writes_only_its_field_and_emits_a_step(room):
    out = template_example(initial_state(room))

    new = out["room"]
    assert 0 <= new.style_dna.warmth <= 1
    # Nothing else changed.
    assert new.model_dump(exclude={"style_dna"}) == room.model_dump(exclude={"style_dna"})
    assert new.style_dna.palette == room.style_dna.palette

    (event,) = out["events"]
    assert isinstance(event, StepEvent)
    assert (event.node, event.label) == (NODE, LABEL)


def test_input_room_is_not_mutated(room):
    before = room.model_dump()
    template_example(initial_state(room))
    assert room.model_dump() == before


def test_no_palette_skips_with_an_event(room):
    room = room.model_copy(update={"style_dna": None})
    out = template_example(initial_state(room))
    assert out["room"] is room
    assert "No palette" in out["events"][0].text


def test_long_llm_text_is_cut_to_140(room):
    llm = FakeListChatModel(responses=["warm " * 100])
    out = template_example(initial_state(room), llm=llm)
    assert len(out["events"][0].text) <= 140


def test_runs_inside_a_langgraph_graph(room):
    from langgraph.graph import END, START, StateGraph

    from backend.graph.state import GraphState

    g = StateGraph(GraphState)
    g.add_node(NODE, template_example)
    g.add_edge(START, NODE)
    g.add_edge(NODE, END)
    final = g.compile().invoke(initial_state(room))

    assert isinstance(final["room"], Room)
    assert [e.node for e in final["events"]] == [NODE]
