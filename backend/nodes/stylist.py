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
5. The LLM: pass `llm=ClaudeAgent()` (Anthropic SDK, Claude Sonnet 5.5 by default, key from .env)
   or any LangChain chat model. The loop itself is in backend/nodes/stylist_agent.py.

Graph state it uses besides the Room:
- fit_requests (from the Solver): when present, the Stylist only swaps those items for real
  products that fit (answer_fit_request, checked with try_product), then clears the list.
- questions: when the Style DNA mixes clashing styles and intake.style_lead is not set, it asks
  which style should lead (answer saved to intake.style_lead) and picks with the top style meanwhile.
  Once answered, picking uses lead_style(...); the Room's style_dna itself is never changed.
"""

from __future__ import annotations

import logging

from pydantic import ValidationError

from backend.graph.events import STEP_TEXT_MAX, step
from backend.graph.state import GraphState, Question, QuestionOption, node_update
from backend.nodes.stylist_agent import (  # noqa: F401  (re-exported for callers and tests)
    AGENT_TOOLS, MAX_RETRIES, MAX_TURNS, AgentResult, ClaudeAgent, room_brief, run_agent,
)
from backend.schemas.room import Room
from backend.tools.catalog import get_catalog
from backend.tools.matching import room_context, to_item
from backend.tools.selection import (
    FitRequestIn, Pick, answer_fit_request, check_selection, fallback_picks, lead_style,
    numbers_ok, selection_items, taste_conflict,
)

NODE = "stylist"
LABEL = "Stylist"

log = logging.getLogger(__name__)


def fit(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= STEP_TEXT_MAX else text[: STEP_TEXT_MAX - 1].rstrip() + "…"


def _run_llm(room: Room, llm) -> AgentResult:
    """ClaudeAgent (Anthropic SDK) or any LangChain chat model."""
    if isinstance(llm, ClaudeAgent):
        result = llm.run(room)
        log.info("stylist on %s: %d turns, %d rejected, %d in / %d out / %d cached tokens",
                 llm.model, result.turns, result.rejected, result.input_tokens,
                 result.output_tokens, result.cache_read_tokens)
        return result
    return run_agent(room, llm)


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
            result = _run_llm(work, llm)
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
