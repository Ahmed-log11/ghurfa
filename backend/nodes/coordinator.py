"""
coordinator.py

Owner: Person 4 (Space)
Purpose: Coordinator agent: runs the flow, resolves Solver/Stylist conflicts, handles edits with confirmation.
Reads (Room state): everything
Writes (Room state): intake

Where the Coordinator works (Ahmed's graph, backend/graph/graph.py):

    room_scout -> coordinator -> taste -> stylist -> solver -> budget -> render
                                            ^           |
                                            +-----------+  does not fit (max 3 tries, graph's loop)

1. The node `coordinator` (this file) runs once, before taste. It reads the intake answers
   saved by POST /rooms/{id}/intake (screen 3, or the chat), makes sure the Room has an
   Intake, and tells screen 5 what the design is for and what was not answered.
2. Conflicts between the Solver and the Stylist: the graph loops Solver -> Stylist on its own.
   When pieces do not fit, the Coordinator agent (backend/nodes/conflict_agent.py, Claude)
   decides what the Stylist should look for again, from the user's priorities, and says why.
   Without Claude, conflict_lines() below says it and every Solver request goes to the Stylist
   ("The 200 cm wardrobe does not fit. Asking the Stylist for one under 160 cm, same style.").
   The Solver node emits these lines with the label "Coordinator" (docs/API.md section 3).
   A size no catalog product reaches is said plainly, never asked for.
3. Edits: POST /rooms/{id}/edit and /edit/confirm (backend/app/routes/design.py), the agent in
   backend/nodes/coordinator_agent.py, and ChangeGate from backend/graph/guardrails.py.

No LLM in this file: the intake summary and conflict_lines() use the Room state, the catalog and
the Solver only.
"""

from __future__ import annotations

import logging

from backend.graph.events import STEP_TEXT_MAX, step
from backend.graph.guardrails import scan_injection
from backend.graph.state import GraphState, node_update
from backend.nodes.intake_questions import QUESTIONS, missing
from backend.schemas.room import Intake, Room

NODE = "coordinator"
LABEL = "Coordinator"
MAX_TRIES = 3  # docs/API.md: every loop stops after 3 tries (the graph's MAX_FIT_TRIES)

log = logging.getLogger(__name__)

_LABELS = {q.id: {o.value: o.en for o in q.options} for q in QUESTIONS}
_NOT_ANSWERED = {
    "who": "who uses the room",
    "budget": "the budget",
    "priorities": "what matters most",
}


def fit(text: str) -> str:
    """Step text is at most 140 characters."""
    text = " ".join(text.split())
    return text if len(text) <= STEP_TEXT_MAX else text[: STEP_TEXT_MAX - 1].rstrip() + "…"


# ------------------------------------------------------------------------- intake summary


def _who(intake: Intake) -> str | None:
    if not intake.users:
        return None
    names = [_LABELS["who"].get(v, v).lower() for v in intake.users.split(",") if v]
    return " and ".join(names) if names else None


def summary(room: Room, intake: Intake) -> list[str]:
    """What screen 5 shows for the Coordinator: what the design is for, then what is missing."""
    r = room.room
    parts = [f"Designing your {r.type}, {r.width_cm:g} x {r.length_cm:g} cm"]
    who = _who(intake)
    if who:
        parts.append(f"for {who}")
    if intake.budget_sar is not None:
        parts.append(f"budget {intake.budget_sar:,.0f} SAR")
    if intake.priorities:
        first = _LABELS["priorities"].get(intake.priorities[0], intake.priorities[0]).lower()
        parts.append(f"{first} first")
    lines = [", ".join(parts) + "."]
    todo = missing(intake)
    if todo:
        lines.append("Not answered yet: " + ", ".join(_NOT_ANSWERED[t] for t in todo)
                     + ". The team chooses by fit and price for now.")
    if intake.keep_items:
        lines.append(f"Keeping {len(intake.keep_items)} of your own piece(s) where they are.")
    return lines


# ------------------------------------------------------------------------- the node


def coordinator(state: GraphState) -> dict:
    """GraphState in, partial update out. Writes intake only when the Room had none."""
    room = state["room"]
    intake = room.intake or Intake()
    if intake.notes and scan_injection(intake.notes):
        # Free text is data: it is never followed. Logged so the team can see it.
        log.warning("room %s: intake notes look like instructions; treated as data", room.id)
    events = [step(NODE, LABEL, fit(t)) for t in summary(room, intake)]
    if room.intake is None:
        return node_update(NODE, room, events=events, intake=intake)
    return node_update(NODE, room, events=events)


# ------------------------------------------------------------------------- Solver <-> Stylist


def _smallest(catalog: list[dict] | None, room: Room, category: str) -> tuple[float, float] | None:
    """Smallest width and depth any catalog product of this category has, for this room type."""
    if catalog is None:
        from backend.tools.edits import load_catalog

        catalog = load_catalog()
    rows = [p for p in catalog if p["category"] == category and p["room_type"] in (room.room.type, "both")]
    if not rows:
        return None
    return min(p["w_cm"] for p in rows), min(p["d_cm"] for p in rows)


def conflict_lines(room: Room, fit_requests: list, catalog: list[dict] | None = None) -> list[str]:
    """The Solver's "does not fit" requests -> what the Coordinator tells screen 5 and the Stylist.

    Every size comes from the request (real free floor found by the Solver) or the catalog.
    When no product in the catalog is that small, the Coordinator says the piece should go or
    another piece should shrink, instead of asking the Stylist for something that cannot exist.
    """
    lines = []
    for r in fit_requests[:MAX_TRIES]:
        cat = r.category.replace("_", " ")
        now = f"The {r.current_w_cm:.0f} cm {cat}" if r.current_w_cm else f"The {cat}"
        if r.max_w_cm is None:
            lines.append(f"{now} has no free spot. Asking the Stylist for a smaller set, or to leave it out.")
            continue
        small = _smallest(catalog, room, r.category)
        if small is not None and (small[0] > r.max_w_cm or small[1] > (r.max_d_cm or small[1])):
            lines.append(f"{now} does not fit, and no {cat} in the catalog is under {r.max_w_cm:.0f} cm. "
                         f"Asking the Stylist to leave it out or shrink another piece.")
            continue
        depth = f" x {r.max_d_cm:.0f}" if r.max_d_cm else ""
        lines.append(f"{now} does not fit. Asking the Stylist for one up to {r.max_w_cm:.0f}{depth} cm, same style.")
    return lines
