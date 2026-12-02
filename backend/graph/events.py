"""
events.py

Owner: Ahmed
Purpose: 'step' and 'done' events (SSE) for screen 5, "The team at work".
Contract: docs/API.md, section 3 (Live events).

    event: step
    data: {"node": "room_scout", "label": "Room scout", "text": "Door on the south wall."}

    event: done
    data: {"room_id": "room_01", "all_rules_pass": true}

Every node emits at least one StepEvent. `text` is at most 140 characters,
in the user's language (Arabic stays readable: JSON is written with ensure_ascii=False).
"""

from __future__ import annotations

import json
from typing import ClassVar, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

STEP_TEXT_MAX = 140

# node ids are snake_case, e.g. "room_scout", "solver", "coordinator"
NODE_ID_PATTERN = r"^[a-z][a-z0-9_]*$"


class _Event(BaseModel):
    """Base for live events: unknown fields rejected, frozen once built."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    event: ClassVar[str]  # SSE event name, not part of the JSON data

    def data_json(self) -> str:
        """The `data:` payload: one line of JSON, exactly the fields in API.md."""
        return json.dumps(self.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":"))

    def to_sse(self) -> str:
        """One full SSE message, ready to write to a text/event-stream response."""
        return f"event: {self.event}\ndata: {self.data_json()}\n\n"


class StepEvent(_Event):
    event: ClassVar[Literal["step"]] = "step"

    node: str = Field(pattern=NODE_ID_PATTERN)   # graph node id
    label: str = Field(min_length=1)             # who the user sees, e.g. "Coordinator"
    text: str = Field(min_length=1, max_length=STEP_TEXT_MAX)


class DoneEvent(_Event):
    event: ClassVar[Literal["done"]] = "done"

    room_id: str = Field(min_length=1)
    all_rules_pass: bool


LiveEvent = Union[StepEvent, DoneEvent]


def step(node: str, label: str, text: str) -> StepEvent:
    """Shortcut for nodes. Raises ValidationError if text is empty or over 140 chars."""
    return StepEvent(node=node, label=label, text=text)


def done(room_id: str, all_rules_pass: bool) -> DoneEvent:
    return DoneEvent(room_id=room_id, all_rules_pass=all_rules_pass)
