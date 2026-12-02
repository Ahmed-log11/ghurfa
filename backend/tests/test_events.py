"""
test_events.py

Owner: Ahmed
Purpose: step / done events match docs/API.md section 3 and serialize as SSE.
"""

import json

import pytest
from pydantic import ValidationError

from backend.graph.events import STEP_TEXT_MAX, DoneEvent, StepEvent, done, step


def _parse_sse(msg: str) -> tuple[str, dict]:
    assert msg.endswith("\n\n")
    event_line, data_line = msg.strip("\n").split("\n")
    assert event_line.startswith("event: ") and data_line.startswith("data: ")
    return event_line[len("event: "):], json.loads(data_line[len("data: "):])


def test_step_matches_api_example():
    ev = step("room_scout", "Room scout", "Door on the south wall, window on the east wall.")
    name, data = _parse_sse(ev.to_sse())
    assert name == "step"
    assert data == {
        "node": "room_scout",
        "label": "Room scout",
        "text": "Door on the south wall, window on the east wall.",
    }


def test_done_matches_api_example():
    name, data = _parse_sse(done("room_01", True).to_sse())
    assert name == "done"
    assert data == {"room_id": "room_01", "all_rules_pass": True}


def test_text_limit_is_140():
    step("solver", "Coordinator", "x" * STEP_TEXT_MAX)  # exactly 140 is fine
    with pytest.raises(ValidationError):
        step("solver", "Coordinator", "x" * (STEP_TEXT_MAX + 1))


def test_arabic_text_stays_readable_and_on_one_line():
    ev = step("stylist", "المنسّق", "اخترت كنبة\nأصغر")
    sse = ev.to_sse()
    assert "المنسّق" in sse                      # not \u escaped
    assert sse.count("\n") == 3                   # event, data, blank line: newline in text is escaped
    assert _parse_sse(sse)[1]["text"] == "اخترت كنبة\nأصغر"


@pytest.mark.parametrize("bad", [
    dict(node="Room Scout", label="Room scout", text="hi"),   # node must be snake_case
    dict(node="room_scout", label="", text="hi"),
    dict(node="room_scout", label="Room scout", text="   "),
    dict(node="room_scout", label="Room scout", text="hi", extra=1),
])
def test_step_rejects_bad_input(bad):
    with pytest.raises(ValidationError):
        StepEvent(**bad)


def test_done_requires_bool_and_room_id():
    with pytest.raises(ValidationError):
        DoneEvent(room_id="", all_rules_pass=True)
    with pytest.raises(ValidationError):
        DoneEvent(room_id="room_01", all_rules_pass="maybe")
