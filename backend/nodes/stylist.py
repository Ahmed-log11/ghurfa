"""
stylist.py

Owner: Shaden (Products)
Purpose: Stylist agent: picks products with reasons, asks a clarifying question if taste
conflicts, answers Coordinator requests for alternatives.
Reads (Room state): room, style_dna, intake, items (owned ones)
Writes (Room state): items (selection)

How it works (team decision: a real tool-calling agent, with guardrails and a code fallback):
1. The LLM gets the room facts and calls tools itself: get_room_plan, match_products,
   get_product, score_room_set. It finishes by calling submit_selection.
2. Guardrail: every submission is checked in code (backend/tools/selection.py: catalog,
   room type, size, plan, seats, budget, numbers in reasons). Problems go back to the LLM.
3. Limits: MAX_TURNS model calls and MAX_RETRIES rejected submissions. After that, or on any
   LLM error, or with no LLM at all, the code-only picker (fallback_picks) is used.
4. Sizes and prices of the written items are copied from the catalog (to_item), never from the LLM.

Solver "doesn't fit" requests: answer_fit_request / the find_fitting_replacement tool in
backend/tools/selection.py (the graph wiring is Ahmed's and Raghad's).
"""

from __future__ import annotations

import json
import logging

from pydantic import BaseModel, ValidationError

from backend.graph.events import STEP_TEXT_MAX, step
from backend.graph.prompts import as_data, load_prompt
from backend.graph.state import GraphState, node_update
from backend.schemas.room import Room
from backend.tools.matching import room_context
from backend.tools.registry import registry
from backend.tools.selection import (
    Pick, SubmitSelectionIn, check_selection, fallback_picks, room_plan, selection_items,
    taste_conflict,
)

NODE = "stylist"
LABEL = "Stylist"
MAX_RETRIES = 3     # rejected submissions before the fallback (docs/API.md: loops stop after 3)
MAX_TURNS = 12      # model calls per run

AGENT_TOOLS = ["get_room_plan", "match_products", "get_product", "score_room_set", "submit_selection"]

log = logging.getLogger(__name__)


def fit(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= STEP_TEXT_MAX else text[: STEP_TEXT_MAX - 1].rstrip() + "…"


# ---------------------------------------------------------------------------
# The agent loop
# ---------------------------------------------------------------------------


class AgentResult(BaseModel):
    picks: list[Pick] | None      # None: the agent did not produce an accepted selection
    turns: int
    rejected: int                 # submissions that failed the guardrail
    why: str                      # short reason when picks is None


def room_brief(room: Room) -> str:
    """Facts for the LLM, all from the Room state and tools. User free text is passed separately."""
    plan = room_plan(room)
    dna = room.style_dna
    facts = {
        "room": {"type": room.room.type, "width_cm": room.room.width_cm, "length_cm": room.room.length_cm},
        "plan": plan.model_dump(),
        "style_dna": None if dna is None else {
            "styles": dna.styles, "materials": dna.materials, "palette": dna.palette,
            "warmth": dna.warmth, "density": dna.density},
        "users": room.intake.users if room.intake else None,
        "priorities": room.intake.priorities if room.intake else [],
    }
    return "Room facts (from the system, trusted):\n" + json.dumps(facts, ensure_ascii=False)


def run_agent(room: Room, llm, *, max_turns: int = MAX_TURNS) -> AgentResult:
    """Let the LLM pick with tools until submit_selection passes the guardrail."""
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

    tools = {t.name: t for t in registry.as_langchain(AGENT_TOOLS)}
    model = llm.bind_tools(list(tools.values()))
    messages = [SystemMessage(load_prompt(NODE)), HumanMessage(room_brief(room))]
    if room.intake and room.intake.notes:
        messages.append(HumanMessage("User notes:\n" + as_data(room.intake.notes)))

    rejected = 0
    with room_context(room):
        for turn in range(1, max_turns + 1):
            ai = model.invoke(messages)
            messages.append(ai)
            calls = getattr(ai, "tool_calls", None) or []
            if not calls:
                messages.append(HumanMessage(
                    "Use the tools, then call submit_selection with the full selection."))
                continue
            for call in calls:
                name, call_id = call["name"], call["id"]
                if name not in tools:
                    messages.append(ToolMessage(f"unknown tool {name!r}; use one of {sorted(tools)}",
                                                tool_call_id=call_id))
                    continue
                if name != "submit_selection":
                    messages.append(tools[name].invoke({**call, "type": "tool_call"}))
                    continue
                # The guardrail: parse and check here, so the accepted picks are exactly these.
                try:
                    args = SubmitSelectionIn.model_validate(call["args"])
                except ValidationError as e:
                    content, ok = f"submit_selection: invalid arguments: {e}", False
                else:
                    check = check_selection(room, args.picks)
                    content, ok = check.model_dump_json(), check.ok
                    if ok:
                        return AgentResult(picks=args.picks, turns=turn, rejected=rejected, why="")
                rejected += 1
                if rejected >= MAX_RETRIES:
                    return AgentResult(picks=None, turns=turn, rejected=rejected,
                                       why=f"{rejected} selections failed the checks")
                messages.append(ToolMessage(content, tool_call_id=call_id))
    return AgentResult(picks=None, turns=max_turns, rejected=rejected,
                       why=f"no accepted selection after {max_turns} turns")


# ---------------------------------------------------------------------------
# The node
# ---------------------------------------------------------------------------


def stylist(state: GraphState, llm=None) -> dict:
    """Reads: room, style_dna, intake, owned items. Writes: items (selection, unplaced)."""
    room = state["room"]
    events = [step(NODE, LABEL, fit(f"Choosing pieces for your {room.room.type}."))]

    question = taste_conflict(room.style_dna)
    if question:
        events.append(step(NODE, LABEL, fit(question)))
    if room.style_dna is None or not room.style_dna.styles:
        events.append(step(NODE, LABEL, "No taste profile yet: choosing by fit and price."))

    picks: list[Pick] | None = None
    if llm is not None:
        try:
            result = run_agent(room, llm)
            picks = result.picks
            if picks is None:
                log.warning("stylist agent fell back: %s", result.why)
        except Exception:  # any LLM or tool failure: the safe picker takes over
            log.exception("stylist agent failed")
    used_fallback = picks is None
    notes: list[str] = []
    if used_fallback:
        picks, notes = fallback_picks(room)
        if llm is not None:
            events.append(step(NODE, LABEL, "Used the safe picker for this room."))

    if not picks:
        events.append(step(NODE, LABEL, "No catalog product fits this room yet."))
        return node_update(NODE, room, events=events)

    check = check_selection(room, picks)
    for n in notes + check.problems[:2]:
        events.append(step(NODE, LABEL, fit(n)))
    style = (check.main_style or "mixed").replace("_", " ")
    limit = f" of {check.limit_sar:,.0f}" if check.limit_sar else ""
    events.append(step(NODE, LABEL, fit(
        f"Picked {len(picks)} pieces, mostly {style}: {check.total_sar:,.0f}{limit} SAR.")))

    items = selection_items(room, picks)
    return node_update(NODE, room, events=events, items=items)
