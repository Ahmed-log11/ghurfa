"""
assist.py

Owner: Ahmed
Purpose: POST /assist: side assistant on any screen, Coordinator in help mode with per-screen tools.

Stub: returns a canned reply per screen. The real version calls the Coordinator (Person 4)
through the tool registry; it never changes the design (that goes through /edit + confirm).
`message` is user text: data, never instructions.
"""

from __future__ import annotations

from fastapi import APIRouter

from backend.app import store
from backend.schemas.api import AssistRequest, AssistResponse, ErrorResponse

router = APIRouter(tags=["assist"])

# MOCK replies, keyed by screen.
_MOCK_REPLIES: dict[str, str] = {
    "setup": "Measure wall to wall at floor level, in cm. A tape measure is enough.",
    "openings": "If the AC isn't detected, add it by hand: pick the wall and drag it into place.",
    "taste": "Pick a palette close to what you like, then add 3 or more inspiration images.",
}
_DEFAULT_REPLY = "I can help with your room, your taste and your design. What do you need?"


@router.post("/assist", response_model=AssistResponse, responses={404: {"model": ErrorResponse}})
def assist(body: AssistRequest) -> AssistResponse:
    if body.room_id is not None:
        store.get_room(body.room_id)  # 404 if the room doesn't exist
    return AssistResponse(reply=_MOCK_REPLIES.get(body.screen, _DEFAULT_REPLY))
