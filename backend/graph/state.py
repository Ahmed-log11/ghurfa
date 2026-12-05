"""
state.py

Owner: Ahmed
Purpose: LangGraph state wrapper around the Room state; helpers so each node updates only its own fields.

How a node uses it (see backend/nodes/_template.py):

    def my_node(state: GraphState) -> dict:
        room = state["room"]
        ...
        return node_update(
            "my_node", room,
            events=[step("my_node", "My label", "What I just did.")],
            budget=new_budget,          # only fields this node owns
        )

Rules this file enforces:
- A node can only write the Room fields listed for it in FIELD_OWNERS.
- Every update is validated against the full Room model (room.py), including the
  cross-checks (openings on their wall, items inside the room, ...).
- Every node returns at least one `step` event for screen 5.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from pydantic import BaseModel

from backend.graph.events import LiveEvent, StepEvent
from backend.schemas.room import Room

# Who may write which Room field. Matches "Who writes what" in docs/API.md.
# Node ids are snake_case and are also used as `node` in step events.
FIELD_OWNERS: dict[str, frozenset[str]] = {
    "room_scout": frozenset({"openings"}),
    "taste": frozenset({"style_dna"}),
    "coordinator": frozenset({"intake"}),
    "stylist": frozenset({"items"}),             # selection
    "solver": frozenset({"items", "checks"}),    # positions + rule results
    "budget": frozenset({"budget"}),
    "render": frozenset({"renders"}),
    # Example node in backend/nodes/_template.py. Copy it, do not ship it.
    "template_example": frozenset({"style_dna"}),
}

# `room` and `photos` are written by the setup routes (POST /rooms, photo upload), not by nodes.


class QuestionOption(BaseModel):
    value: str   # what is written to `answer_field` when the user picks it
    label: str   # what the user sees


class Question(BaseModel):
    """A question a node needs the user to answer before it can do its best work.

    The node keeps going with a sensible default; the /design route shows the question,
    the user's answer is saved to `answer_field` (e.g. through POST /rooms/{id}/intake),
    and the next run reads it.
    """

    node: str
    id: str                       # stable id, e.g. "style_lead"
    text: str
    options: list[QuestionOption]
    answer_field: str             # Room field the answer goes to, e.g. "intake.style_lead"


class GraphState(TypedDict):
    """What flows between LangGraph nodes.

    room:         the shared Room state. A node returns a new Room; it never edits in place.
    events:       live events for screen 5. Each node's events are appended (operator.add),
                  so the /design route can stream them as nodes finish.
    fit_requests: Solver -> Stylist. "Doesn't fit" requests, each a FitRequest.as_dict()
                  from backend/tools/solver/placement.py. The Stylist answers them and clears
                  the list (returns []).
    questions:    open questions for the user (Question). The node that asks owns its
                  entries: it returns the full list again on every run ([] when none).
    Nodes read the last two with state.get(...), so states built without them still work.
    """

    room: Room
    events: Annotated[list[LiveEvent], operator.add]
    fit_requests: list[dict[str, Any]]
    questions: list[Question]


class OwnershipError(PermissionError):
    """A node tried to write a Room field it does not own."""


def _plain(value: Any) -> Any:
    """Models -> dicts (with JSON aliases such as "pass"), so the whole Room can be re-validated."""
    if isinstance(value, BaseModel):
        return value.model_dump(by_alias=True)
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def update_room(room: Room, node: str, **changes: Any) -> Room:
    """Return a new Room with `changes` applied, after checking ownership and validating everything."""
    if node not in FIELD_OWNERS:
        raise OwnershipError(f"unknown node {node!r}; add it to FIELD_OWNERS in graph/state.py")
    unknown = set(changes) - set(Room.model_fields)
    if unknown:
        raise OwnershipError(f"{node}: {sorted(unknown)} are not Room fields")
    not_owned = set(changes) - FIELD_OWNERS[node]
    if not_owned:
        raise OwnershipError(
            f"{node} may only write {sorted(FIELD_OWNERS[node])}, tried {sorted(not_owned)}"
        )
    data = room.model_dump(by_alias=True)
    data.update({k: _plain(v) for k, v in changes.items()})
    return Room.model_validate(data)  # raises ValidationError if the result breaks the contract


def node_update(node: str, room: Room, *, events: list[StepEvent], **changes: Any) -> dict[str, Any]:
    """What a node returns to LangGraph: the updated room plus its step events."""
    if not events or not all(isinstance(e, StepEvent) for e in events):
        raise ValueError(f"{node} must return at least one step event")
    if any(e.node != node for e in events):
        raise ValueError(f"{node} returned a step event for another node")
    new_room = update_room(room, node, **changes) if changes else room
    return {"room": new_room, "events": list(events)}


def initial_state(room: Room) -> GraphState:
    return {"room": room, "events": [], "fit_requests": [], "questions": []}
