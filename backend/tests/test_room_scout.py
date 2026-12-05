"""
test_room_scout.py

Owner: Person 2 (Vision)
Purpose: Tests for the detection tool (box -> wall offset) and the room_scout node,
run on data/rooms/sample_room.json with a fake detector (no YOLO weights needed).

Sample room: 420 cm wide (north/south walls), 380 cm long (east/west walls).
"""

import json
from pathlib import Path

import pytest

from backend.graph.events import StepEvent
from backend.graph.state import initial_state
from backend.nodes.room_scout import (
    LABEL,
    MAX_PHOTO_ASKS,
    NODE,
    photo_request,
    room_scout,
)
from backend.schemas.room import Opening, Photo, Room
from backend.tools.detection import (
    Detection,
    PhotoDetections,
    box_to_wall_span,
    merge_openings,
)
from backend.tools.registry import registry

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"


@pytest.fixture
def room() -> Room:
    return Room.model_validate(json.loads(SAMPLE.read_text(encoding="utf-8")))


def fake_detector(*dets: Detection, width: float = 1000):
    """A detector that returns the same boxes for every photo."""

    def detect(photo: Photo) -> PhotoDetections:
        return PhotoDetections(
            photo_id=photo.id, wall=photo.wall, image_width_px=width, detections=list(dets)
        )

    return detect


def box(kind, x1, x2, conf):
    return Detection(kind=kind, x1=x1, y1=100, x2=x2, y2=400, confidence=conf)


# ---------------------------------------------------------------------------
# Geometry: offsets follow docs/API.md "Coordinates"
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "wall, wall_len, expected",
    [
        ("north", 420, (42.0, 84.0)),    # image left = west end
        ("east", 380, (38.0, 76.0)),     # image left = north end
        ("south", 420, (294.0, 84.0)),   # image left = east end -> flipped
        ("west", 380, (266.0, 76.0)),    # image left = south end -> flipped
    ],
)
def test_box_maps_to_wall_offset(wall, wall_len, expected):
    assert box_to_wall_span(100, 300, wall, wall_len, 1000) == expected


def test_wall_edges_in_the_photo_are_used():
    # Wall spans pixels 100..900 of a 1000 px photo: 800 px = 420 cm.
    assert box_to_wall_span(100, 500, "north", 420, 1000, 100, 900) == (0.0, 210.0)


def test_box_outside_the_wall_is_dropped():
    assert box_to_wall_span(0, 90, "north", 420, 1000, 100, 900) is None


def test_overlapping_detections_merge_keeping_the_most_confident():
    a = Opening(kind="window", wall="east", offset_cm=100, width_cm=150, confidence=0.7)
    b = Opening(kind="window", wall="east", offset_cm=110, width_cm=140, confidence=0.9)
    c = Opening(kind="door", wall="east", offset_cm=110, width_cm=90, confidence=0.8)
    merged = merge_openings([a, b, c])
    assert b in merged and c in merged and a not in merged


def test_tool_reports_unsure_walls(room):
    out = registry.call("map_openings_to_walls", {
        "room": room.room.model_dump(),
        "photos": [PhotoDetections(
            photo_id="ph_1", wall="north", image_width_px=1000,
            detections=[box("ac", 700, 950, 0.5)],
        ).model_dump()],
    })
    assert out.unsure_walls == ["north"]
    assert out.openings[0].confirmed is False


# ---------------------------------------------------------------------------
# The node
# ---------------------------------------------------------------------------


def test_writes_only_openings_and_keeps_confirmed_ones(room):
    out = room_scout(initial_state(room), detector=fake_detector(box("ac", 700, 950, 0.9)))
    new = out["room"]

    assert new.model_dump(exclude={"openings"}) == room.model_dump(exclude={"openings"})
    confirmed_before = [o for o in room.openings if o.confirmed]
    assert all(o in new.openings for o in confirmed_before)
    # The old unsure AC is replaced by the new, confident one.
    acs = [o for o in new.openings if o.kind == "ac"]
    assert len(acs) == 1 and acs[0].confidence == 0.9 and acs[0].wall == "north"

    first = out["events"][0]
    assert isinstance(first, StepEvent) and (first.node, first.label) == (NODE, LABEL)
    assert "AC on the north wall" in first.text
    assert len(out["events"]) == 1  # confident: no "add a photo"


def test_detection_on_top_of_a_confirmed_opening_is_ignored(room):
    # The user already confirmed every opening, including the AC on the north wall.
    openings = [o.model_copy(update={"confirmed": True}) for o in room.openings]
    room = room.model_copy(update={"openings": openings})
    out = room_scout(initial_state(room), detector=fake_detector(box("ac", 714, 952, 0.99)))
    acs = [o for o in out["room"].openings if o.kind == "ac"]
    assert len(acs) == 1 and acs[0].confidence == 0.64  # the user's one stays


def test_low_confidence_asks_for_another_photo(room):
    out = room_scout(initial_state(room), detector=fake_detector(box("window", 200, 500, 0.5)))
    texts = [e.text for e in out["events"]]
    assert any("add a photo of the north wall" in t for t in texts)
    assert all(len(t) <= 140 for t in texts)


def test_stops_asking_after_three_tries(room):
    unsure = [Opening(kind="ac", wall="north", offset_cm=0, width_cm=100, confidence=0.4)]
    assert "add a photo" in photo_request(unsure, MAX_PHOTO_ASKS - 1)
    assert "drag them into place" in photo_request(unsure, MAX_PHOTO_ASKS)
    sure = [Opening(kind="ac", wall="north", offset_cm=0, width_cm=100, confidence=0.9)]
    assert photo_request(sure, 0) is None


def test_no_detector_changes_nothing(room, monkeypatch):
    monkeypatch.delenv("GHURFA_YOLO_WEIGHTS", raising=False)
    out = room_scout(initial_state(room))
    assert out["room"] is room
    assert "Detector not ready" in out["events"][0].text


def test_input_room_is_not_mutated(room):
    before = room.model_dump()
    room_scout(initial_state(room), detector=fake_detector(box("door", 0, 200, 0.95)))
    assert room.model_dump() == before


def test_runs_inside_a_langgraph_graph(room):
    from functools import partial

    from langgraph.graph import END, START, StateGraph

    from backend.graph.state import GraphState

    g = StateGraph(GraphState)
    g.add_node(NODE, partial(room_scout, detector=fake_detector(box("ac", 700, 950, 0.9))))
    g.add_edge(START, NODE)
    g.add_edge(NODE, END)
    final = g.compile().invoke(initial_state(room))

    assert isinstance(final["room"], Room)
    assert [e.node for e in final["events"]] == [NODE]
