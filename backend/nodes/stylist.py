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

Graph state it uses besides the Room:
- fit_requests (from the Solver): when present, the Stylist only swaps those items for real
  products that fit (answer_fit_request, checked with try_product), then clears the list.
- questions: when the Style DNA mixes clashing styles and intake.style_lead is not set, it asks
  which style should lead (answer saved to intake.style_lead) and picks with the top style meanwhile.
  Once answered, picking uses lead_style(...); the Room's style_dna itself is never changed.
"""

from __future__ import annotations

import json
import logging

from pydantic import BaseModel, ValidationError

from backend.graph.events import STEP_TEXT_MAX, step
from backend.graph.prompts import as_data, load_prompt
from backend.graph.state import GraphState, Question, QuestionOption, node_update
from backend.schemas.room import Room
from backend.tools.catalog import get_catalog
from backend.tools.matching import room_context, to_item
from backend.tools.registry import registry
from backend.tools.selection import (
    FitRequestIn, Pick, SubmitSelectionIn, answer_fit_request, check_selection, fallback_picks,
    lead_style, numbers_ok, room_plan, selection_items, taste_conflict,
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


def _label(style: str) -> str:
    return style.replace("_", " ").title()


def style_question(room: Room) -> Question | None:
    """Ask which style leads when the Style DNA mixes clashing styles and the user hasn't said."""
    if room.intake and room.intake.style_lead:
        return None
    clash = taste_conflict(room.style_dna)
    if clash is None:
        return None
    a, b = clash
    return Question(
        node=NODE, id="style_lead",
        text=f"Your picks mix {_label(a)} and {_label(b)}. Which should lead the room?",
        options=[QuestionOption(value=a, label=_label(a)), QuestionOption(value=b, label=_label(b))],
        answer_field="intake.style_lead",
    )


def answer_fit_requests(state: GraphState) -> dict:
    """Solver said some items don't fit: swap each for a real product that does, or say why not.
    Other items stay as they are. Replaced items are unplaced, so the Solver places them again."""
    room = state["room"]
    events = [step(NODE, LABEL, fit(f"Finding smaller pieces for {len(state['fit_requests'])} spot(s)."))]
    items = list(room.items)
    catalog = get_catalog()
    with room_context(room):
        for raw in state["fit_requests"]:
            try:
                req = FitRequestIn.model_validate(raw)
                ans = answer_fit_request(room, req)
            except (ValidationError, ValueError, KeyError) as e:
                log.warning("fit request skipped: %s (%s)", raw, e)
                events.append(step(NODE, LABEL, fit(f"Could not use a fit request: {e}")))
                continue
            cat = req.category.replace("_", " ")
            if ans.product_id is None:
                events.append(step(NODE, LABEL, fit(f"No {cat} in the catalog fits that space.")))
                continue
            new = catalog.get(ans.product_id)
            reason = f"{new.name}: fits the free space, same style as before"
            if len(reason) > 160 or not numbers_ok(reason, new):
                reason = "Fits the free space, same style as before"
            items[req.item_index] = to_item(new.product_id, reason)
            events.append(step(NODE, LABEL, fit(f"Swapped the {cat} for {new.name}.")))
    out = node_update(NODE, room, events=events, items=items) if items != room.items else \
        node_update(NODE, room, events=events)
    return {**out, "fit_requests": []}


def stylist(state: GraphState, llm=None) -> dict:
    """Reads: room, style_dna, intake (style_lead), owned items; fit_requests from the Solver.
    Writes: items (selection, unplaced); questions (style_lead) and clears fit_requests."""
    if state.get("fit_requests"):
        return answer_fit_requests(state)

    room = state["room"]
    events = [step(NODE, LABEL, fit(f"Choosing pieces for your {room.room.type}."))]

    question = style_question(room)
    if question:
        events.append(step(NODE, LABEL, fit(question.text)))
    if room.style_dna is None or not room.style_dna.styles:
        events.append(step(NODE, LABEL, "No taste profile yet: choosing by fit and price."))

    # Picking uses the user's chosen lead style, if any; the written Room keeps its style_dna.
    lead = room.intake.style_lead if room.intake else None
    work = room.model_copy(update={"style_dna": lead_style(room.style_dna, lead)}) if lead else room
    if lead:
        events.append(step(NODE, LABEL, fit(f"Leading with {_label(lead)}, as you chose.")))
    out = _pick(room, work, events, llm)
    return {**out, "questions": [question] if question else []}


def _pick(room: Room, work: Room, events: list, llm) -> dict:
    picks: list[Pick] | None = None
    if llm is not None:
        try:
            result = run_agent(work, llm)
            picks = result.picks
            if picks is None:
                log.warning("stylist agent fell back: %s", result.why)
        except Exception:  # any LLM or tool failure: the safe picker takes over
            log.exception("stylist agent failed")
    used_fallback = picks is None
    notes: list[str] = []
    if used_fallback:
        picks, notes = fallback_picks(work)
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
