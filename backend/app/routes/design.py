"""
design.py

Owner: Person 4 (Space)
Purpose: POST /rooms/{id}/intake, POST /rooms/{id}/design (SSE), POST /rooms/{id}/edit, POST /rooms/{id}/edit/confirm.
Writes (Room state): intake, items, checks

Every route needs a signed-in user and loads the room with store.get_room_for_user (404 for
someone else's room), like backend/app/routes/taste.py.

- /intake   saves answers from screen 3 (taps) and/or free text. Unanswered fields keep their value.
- /design   runs Ahmed's graph (run_design) and streams its events as SSE. The Room the nodes
            built is saved when the run ends.
- /edit     one free-text message: a change request (proposed with the Solver, held in a
            ChangeGate until the user answers), intake answers in words (saved), or a yes / no
            to the change that is waiting (applied or dropped, like /edit/confirm).
- /edit/confirm  {"accept": true} applies the held changes (sizes and prices from the catalog,
            rules checked again); {"accept": false} drops them. Nothing changes before that.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from backend.app import store
from backend.app.errors import ApiError
from backend.app.routes.auth import current_user
from backend.graph.events import DoneEvent
from backend.graph.guardrails import ChangeGate, NoPendingChange, untrusted
from backend.graph.state import update_room
from backend.nodes.coordinator_agent import get_llm, handle_message
from backend.nodes.intake_questions import IntakeAnswers, apply_intake, missing
from backend.schemas.api import ErrorResponse, User
from backend.schemas.room import Intake, Room
from backend.tools.budget import PriceMismatchError, budget_report
from backend.tools.catalog import CatalogError
from backend.tools.edits import ApplyError, apply_changes

router = APIRouter(prefix="/rooms/{room_id}", tags=["design"])
log = logging.getLogger(__name__)

_ERRORS = {401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}

gate = ChangeGate()  # one pending proposal per room, until /edit/confirm


def _room(room_id: str, user: User) -> Room:
    return store.get_room_for_user(room_id, user.id)


# ------------------------------------------------------------------------- intake


class IntakeResponse(BaseModel):
    intake: Intake
    missing: list[str]  # questions still unanswered: "who", "budget", "priorities"


@router.post("/intake", response_model=IntakeResponse, responses=_ERRORS)
def save_intake(room_id: str, body: IntakeAnswers, user: User = Depends(current_user)) -> IntakeResponse:
    """Save intake answers: taps from screen 3 and/or free text. Unanswered fields keep their value."""
    room = _room(room_id, user)
    try:
        updated = apply_intake(room, body)
    except ValueError as exc:  # an option that does not exist, or a Room that would not validate
        raise ApiError(422, "invalid_request", str(exc).splitlines()[0]) from exc
    saved = store.save_room(updated)
    return IntakeResponse(intake=saved.intake, missing=missing(saved.intake))


# ------------------------------------------------------------------------- design (SSE)


def _recording(nodes: dict, last: dict) -> dict:
    """Wrap each node so the route knows the Room the graph ends with (run_design yields events
    only). A room is kept only after it passes the graph's own ownership check."""
    from backend.graph.graph import _check_update

    def wrap(name, fn):
        def node(state):
            out = fn(state)
            _check_update(name, state["room"], out)  # raises: the graph turns it into a failed step
            last["room"] = out["room"]
            return out
        return node

    return {name: wrap(name, fn) for name, fn in nodes.items()}


def design_stream(room: Room, nodes: dict | None = None) -> Iterator[str]:
    """SSE text for the whole design run; the final Room is saved just before the done event."""
    from backend.graph.graph import load_nodes, run_design

    last = {"room": room}
    for ev in run_design(room, _recording(nodes if nodes is not None else load_nodes(), last)):
        if isinstance(ev, DoneEvent) and last["room"] is not room:
            try:
                store.save_room(last["room"])
            except Exception:  # the stream still ends with its done event
                log.exception("could not save the design of room %s", room.id)
        yield ev.to_sse()


@router.post("/design", responses=_ERRORS, response_class=StreamingResponse)
def design(room_id: str, user: User = Depends(current_user)) -> StreamingResponse:
    """Run the full graph; streams `step` events and one `done` event (docs/API.md section 3)."""
    room = _room(room_id, user)
    if gate.pending(room_id):  # a new design drops a change still waiting for an answer
        gate.resolve(room_id, accept=False)
    return StreamingResponse(design_stream(room), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ------------------------------------------------------------------------- edits


class EditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=500)


class EditResponse(BaseModel):
    reply: str
    proposed_changes: list[dict]
    requires_confirmation: bool
    applied: bool = False  # true when this message was a yes that applied the waiting change


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accept: bool


class ConfirmResponse(BaseModel):
    applied: bool
    room: Room


@router.post("/edit", response_model=EditResponse, responses=_ERRORS)
def edit(room_id: str, body: EditRequest, user: User = Depends(current_user)) -> EditResponse:
    """Free-text message: a change request (proposed, nothing changes until the user's yes),
    intake answers in words (saved), or a yes / no to the change that is waiting.
    Claude understands it when it is set up, else the rules."""
    room = _room(room_id, user)
    text = untrusted(body.message, "edit_message")
    if text.suspicious:  # data, never instructions: logged, then handled like any request
        log.warning("room %s: edit message looks like instructions: %s", room_id, text.flags)
    held = gate.pending(room_id)
    result = handle_message(room, text.text, get_llm(), pending=held.changes if held else None)
    if result.intake is not None:  # answers given in words: saved like POST /intake
        room = store.save_room(update_room(room, "coordinator", intake=result.intake))
    proposal = result.proposal
    if proposal is not None and proposal.requires_confirmation and proposal.changes:
        held = gate.propose(room_id, proposal.changes, reply=result.reply)  # replaces an older one
        changes = [c.model_dump(exclude_none=True) for c in held.changes]
        return EditResponse(reply=result.reply, proposed_changes=changes, requires_confirmation=True)
    if held is not None and result.decision is not None:  # "yes" / "no" in the chat
        _resolve(room_id, room, result.decision)
        return EditResponse(reply=result.reply, proposed_changes=[], requires_confirmation=False,
                            applied=result.decision)
    if held is not None:  # a new message that proposes nothing drops the old proposal
        gate.resolve(room_id, accept=False)
    return EditResponse(reply=result.reply, proposed_changes=[], requires_confirmation=False)


def _resolve(room_id: str, room: Room, accept: bool) -> Room:
    try:
        changes = gate.resolve(room_id, accept)
    except NoPendingChange:
        raise ApiError(422, "invalid_request", "No change is waiting for confirmation: send /edit first") from None
    if not accept:
        return room
    try:
        new = apply_changes(room, changes)
    except (ApplyError, ValueError) as exc:  # the room changed since the proposal
        raise ApiError(422, "invalid_request", f"The change no longer fits this room: {exc}") from None
    return store.save_room(_with_budget(new))


def _with_budget(room: Room) -> Room:
    """The pieces changed, so the old total is wrong: price the room again with Shaden's
    budget_report, written as the budget node (it owns `budget`), like the shopping swap route."""
    from backend.nodes.budget import MAX_SUGGESTIONS

    try:
        report = budget_report(room, max_suggestions=MAX_SUGGESTIONS, check_fit=False)
    except (PriceMismatchError, KeyError, CatalogError) as exc:  # keep the edit, skip the total
        log.warning("room %s: could not price the edited room: %s", room.id, exc)
        return room
    return update_room(room, "budget", budget=report.to_budget())


@router.post("/edit/confirm", response_model=ConfirmResponse, responses=_ERRORS)
def confirm_edit(room_id: str, body: ConfirmRequest, user: User = Depends(current_user)) -> ConfirmResponse:
    """The yes / no button: {"accept": true} applies the held changes, false drops them."""
    room = _room(room_id, user)
    new = _resolve(room_id, room, body.accept)
    return ConfirmResponse(applied=body.accept, room=new)
